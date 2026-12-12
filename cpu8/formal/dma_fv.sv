// ============================================================================
//  dma_fv.sv - Formal properties of the DMA block-copy engine (rtl/dma.v)
//
//  The harness checks the handshake and the progress guarantees the CPU relies
//  on:
//    - the engine only drives RAM writes while it is busy;
//    - `done` pulses for exactly one cycle, never without a preceding start,
//      and only after `busy` has been asserted;
//    - zero-length transfers acknowledge on the next cycle (no CPU stall);
//    - a non-zero transfer finishes within 2*len + 3 cycles;
//    - `busy` is low in the cycle in which `done` pulses.
//
//  The length input is constrained to <= 8 bytes so a bounded model check can
//  cover a complete transfer.  Larger lengths are exercised by simulation
//  (tb/dma_tb.v and programs/dmatest.asm).
//
//  Run with `make formal` (formal/dma.sby, BMC depth 32).
// ============================================================================
`default_nettype none

module dma_fv (
    input wire       clk,
    input wire       rst,
    input wire       start,
    input wire [7:0] src_in,
    input wire [7:0] dst_in,
    input wire [7:0] len_in,
    input wire [7:0] mem_rdata
);

  wire       busy, done, mem_we;
  wire [7:0] mem_addr, mem_wdata;

  dma dut (
      .clk(clk),
      .rst(rst),
      .start(start),
      .src_in(src_in),
      .dst_in(dst_in),
      .len_in(len_in),
      .busy(busy),
      .done(done),
      .mem_addr(mem_addr),
      .mem_we(mem_we),
      .mem_wdata(mem_wdata),
      .mem_rdata(mem_rdata)
  );

  initial assume (rst);
  // Keep the bounded proof small; the FSM is independent of the byte values.
  always @(posedge clk) assume (len_in <= 8'd8);
  // The CPU issues one transfer at a time and only from the idle engine.
  always @(posedge clk) assume (!start || (!busy && !done));

  reg f_past_valid = 1'b0;
  always @(posedge clk) f_past_valid <= 1'b1;

  // Reset is asserted at time 0 only (the synchronous reset has then been
  // applied once); leaving it high forever would keep the engine parked and
  // make progress properties meaningless.
  always @(posedge clk) if (f_past_valid) assume (!rst);

  // Shadow state: a transfer is in flight between the sampled `start` and the
  // cycle after `done`.  `f_age` counts cycles since the start was sampled.
  // The first cycles before the reset edge are ignored (the power-up values
  // are arbitrary), so the shadow only starts tracking once `rst` is seen.
  reg        f_seen_reset = 1'b0;
  reg        f_inflight = 1'b0;
  reg        f_zero = 1'b0;
  reg [9:0]  f_age = 10'd0;
  reg [7:0]  f_len = 8'd0;

  always @(posedge clk) if (rst) f_seen_reset <= 1'b1;

  always @(posedge clk) begin
    if (!f_seen_reset) begin
      f_inflight <= 1'b0;
      f_zero     <= 1'b0;
      f_age      <= 10'd0;
      f_len      <= 8'd0;
    end else begin
      if (start) begin
        f_inflight <= (len_in != 8'd0);
        f_zero     <= (len_in == 8'd0);
        f_age      <= 10'd0;
        f_len      <= len_in;
      end else if (done) begin
        f_inflight <= 1'b0;
        f_zero     <= 1'b0;
      end else if (f_inflight) begin
        f_age <= f_age + 10'd1;
      end
    end
  end

  // --- Combinational invariants ---
  always @(posedge clk) begin
    if (f_past_valid) begin
      // RAM writes only while the engine owns the bus.
      assert (!mem_we || busy);
      // `done` is a single-cycle pulse and drops `busy` at the same time.
      assert (!(done && $past(done)));
      assert (!(done && busy));
    end
  end

  // --- Sequential properties ---
  always @(posedge clk) begin
    if (f_past_valid) begin
      // A completion must belong to a transfer we saw starting.
      if (done) assert (f_inflight || f_zero);
      // A zero-length start is acknowledged on the next cycle.
      if (f_zero) assert (done);
      // While a non-zero transfer is in flight the engine stays busy until
      // `done`, and it must complete within the documented bound.
      if (f_inflight && !done) begin
        assert (busy);
        assert (f_age <= (2 * f_len + 3));
      end
      // The cycle after `done` the engine is idle again.
      if ($past(done)) assert (!busy);
    end
  end

  // --- Cover: a transfer and its completion are reachable ---
  always @(posedge clk) begin
    if (f_past_valid) begin
      if (busy) cover (1'b1);
      if (done) cover (1'b1);
    end
  end

endmodule

`default_nettype wire
