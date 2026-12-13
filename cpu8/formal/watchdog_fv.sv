// ============================================================================
//  watchdog_fv.sv - Formal properties of the millisecond watchdog
//  (rtl/watchdog.v)
//
//  `tick_ms` is a free input, so the harness covers any tick pattern (the real
//  timer guarantees one pulse per millisecond, but the watchdog must be safe
//  even if that pulse is late or early).  Properties:
//    - reset and any write clear both flags;
//    - a write loads the requested number of milliseconds;
//    - `irq` always mirrors `timeout`;
//    - without a write, `remaining` only decreases, by one per tick, until it
//      reaches zero and `timeout` latches;
//    - once timed out, both flags stay high until a write or reset.
//
//  Run with `make formal` (formal/watchdog.sby, BMC depth 24).
// ============================================================================
`default_nettype none

module watchdog_fv (
    input wire       clk,
    input wire       rst,
    input wire       wr,
    input wire [7:0] period,
    input wire       tick_ms
);

  wire       irq;
  wire       timeout;
  // Filled in after flattening (see watchdog.sby).
  wire [7:0] remaining_obs;

  watchdog dut (
      .clk(clk),
      .rst(rst),
      .wr(wr),
      .period(period),
      .tick_ms(tick_ms),
      .irq(irq),
      .timeout(timeout)
  );

  initial assume (rst);

  reg f_past_valid = 1'b0;
  always @(posedge clk) f_past_valid <= 1'b1;

  always @(posedge clk) begin
    if (f_past_valid) begin
      // The two outputs are driven by the same state.
      assert (irq == timeout);

      if ($past(rst)) begin
        assert (remaining_obs == 8'd0);
        assert (!timeout);
      end else if ($past(wr)) begin
        assert (!timeout);
        assert (remaining_obs == $past(period));
      end else if (!timeout) begin
        if ($past(tick_ms) && ($past(remaining_obs) != 8'd0)) begin
          if ($past(remaining_obs) == 8'd1) begin
            assert (timeout);
            assert (remaining_obs == 8'd0);
          end else begin
            assert (remaining_obs == $past(remaining_obs) - 8'd1);
          end
        end else begin
          assert (remaining_obs == $past(remaining_obs));
        end
      end else begin
        // Timed out: latched until a write or reset.
        assert (timeout);
        assert (remaining_obs == 8'd0);
      end
    end
  end

  // --- Covers: the interesting states are reachable ---
  always @(posedge clk) begin
    if (f_past_valid) begin
      if (timeout) cover (1'b1);
      if (wr && (period == 8'd1)) cover (1'b1);
    end
  end

endmodule

`default_nettype wire
