// ============================================================================
//  dma_tb.v - DMA block-copy engine testbench
//
//  Uses the real `ram` module so the falling-edge read timing is identical to
//  the CPU.  Covers: forward copy, overlapping copy with dst > src (memmove
//  backwards), overlapping copy with dst < src (safe forward), zero-length
//  no-op, wrap-around at address 0xFF and a single-byte transfer.
// ============================================================================
`timescale 1ns / 1ps
`default_nettype none

module dma_tb;

  reg clk = 1'b0;
  always #5 clk = ~clk;

  reg rst = 1'b1;
  reg start = 1'b0;
  reg [7:0] src_in = 8'h00;
  reg [7:0] dst_in = 8'h00;
  reg [7:0] len_in = 8'h00;

  wire busy;
  wire done;
  wire mem_we;
  wire [7:0] mem_addr;
  wire [7:0] mem_wdata;
  wire [7:0] mem_rdata;

  integer errors = 0;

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

  ram u_ram (
      .clk(clk),
      .rst(rst),
      .we(mem_we),
      .addr(mem_addr),
      .wdata(mem_wdata),
      .rdata(mem_rdata)
  );

  task check_byte;
    input [7:0] addr;
    input [7:0] expected;
    input [8*32-1:0] label;
    begin
      if (u_ram.mem[addr] !== expected) begin
        $display("  FAIL: %0s: mem[%02X] = %02X, expected %02X", label, addr, u_ram.mem[addr],
                 expected);
        errors = errors + 1;
      end
    end
  endtask

  task run_dma;
    input [7:0] src;
    input [7:0] dst;
    input [7:0] len;
    input [8*32-1:0] label;
    integer guard;
    begin
      // Let the previous `done` pulse retire before checking idle.
      @(posedge clk);
      #1;
      if (busy || done) begin
        $display("  FAIL: %0s: engine busy before start", label);
        errors = errors + 1;
      end
      src_in = src;
      dst_in = dst;
      len_in = len;
      start  = 1'b1;
      @(posedge clk);
      #1;
      start = 1'b0;

      guard = 0;
      while (!done && guard < 600) begin
        @(posedge clk);
        #1;
        guard = guard + 1;
      end
      if (!done) begin
        $display("  FAIL: %0s: done never pulsed", label);
        errors = errors + 1;
      end else begin
        $display("  %0s: done after %0d cycles ok", label, guard);
      end
      #1;
      if (busy) begin
        $display("  FAIL: %0s: still busy after done", label);
        errors = errors + 1;
      end
    end
  endtask

  initial begin
    $dumpfile("build/dma_tb.vcd");
    $dumpvars(0, dma_tb);

    repeat (2) @(posedge clk);
    rst = 1'b0;
    #1;

    // 1) Forward copy to a non-overlapping destination.
    u_ram.mem[8'h40] = 8'h11;
    u_ram.mem[8'h41] = 8'h22;
    u_ram.mem[8'h42] = 8'h33;
    u_ram.mem[8'h43] = 8'h44;
    run_dma(8'h40, 8'h50, 8'd4, "forward copy");
    check_byte(8'h50, 8'h11, "forward copy");
    check_byte(8'h51, 8'h22, "forward copy");
    check_byte(8'h52, 8'h33, "forward copy");
    check_byte(8'h53, 8'h44, "forward copy");
    check_byte(8'h40, 8'h11, "source untouched");

    // 2) Overlapping copy with dst > src: must walk backwards.
    u_ram.mem[8'hA0] = 8'h11;
    u_ram.mem[8'hA1] = 8'h22;
    u_ram.mem[8'hA2] = 8'h33;
    u_ram.mem[8'hA3] = 8'h44;
    run_dma(8'hA0, 8'hA1, 8'd3, "overlap dst>src");
    check_byte(8'hA0, 8'h11, "overlap dst>src");
    check_byte(8'hA1, 8'h11, "overlap dst>src");
    check_byte(8'hA2, 8'h22, "overlap dst>src");
    check_byte(8'hA3, 8'h33, "overlap dst>src");

    // 3) Overlapping copy with dst < src: forward copy is safe.
    u_ram.mem[8'hB0] = 8'h11;
    u_ram.mem[8'hB1] = 8'h22;
    u_ram.mem[8'hB2] = 8'h33;
    u_ram.mem[8'hB3] = 8'h44;
    u_ram.mem[8'hB4] = 8'h55;
    run_dma(8'hB2, 8'hB0, 8'd3, "overlap dst<src");
    check_byte(8'hB0, 8'h33, "overlap dst<src");
    check_byte(8'hB1, 8'h44, "overlap dst<src");
    check_byte(8'hB2, 8'h55, "overlap dst<src");

    // 4) Zero length: no-op, but done must still pulse (CPU must not stall).
    u_ram.mem[8'h60] = 8'hAA;
    run_dma(8'h40, 8'h60, 8'd0, "zero length");
    check_byte(8'h60, 8'hAA, "zero length");

    // 5) Source wraps around 0xFF.
    u_ram.mem[8'hFE] = 8'hDE;
    u_ram.mem[8'hFF] = 8'hAD;
    u_ram.mem[8'h00] = 8'hBE;
    u_ram.mem[8'h01] = 8'hEF;
    run_dma(8'hFE, 8'h20, 8'd4, "wrap source");
    check_byte(8'h20, 8'hDE, "wrap source");
    check_byte(8'h21, 8'hAD, "wrap source");
    check_byte(8'h22, 8'hBE, "wrap source");
    check_byte(8'h23, 8'hEF, "wrap source");

    // 6) Single byte.
    u_ram.mem[8'h70] = 8'h77;
    run_dma(8'h70, 8'h71, 8'd1, "single byte");
    check_byte(8'h71, 8'h77, "single byte");

    if (errors == 0) $display("DMA: ALL TESTS PASSED");
    else $display("DMA: %0d FAILURES", errors);

    if (errors != 0) $fatal(1, "DMA: there are failures, check above");
    $finish;
  end

endmodule

`default_nettype wire
