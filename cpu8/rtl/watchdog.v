// ============================================================================
//  watchdog.v - Programmable watchdog timer
//
//  Counts down from a period given in milliseconds, ticking on the shared
//  `tick_ms` pulse (normally the timer's free-running millisecond prescaler).
//  When it reaches zero it sets `timeout` and raises the level `irq`.  Writing
//  0 disables it and clears the flags; any write rearms it and clears both.
//
//  Reusing the timer's prescaler saves a 16-bit counter and its comparator on
//  the iCE40HX1K, where the design is area-bound.
// ============================================================================
`timescale 1ns / 1ps
`default_nettype none

module watchdog (
    input  wire       clk,
    input  wire       rst,
    input  wire       wr,
    input  wire [7:0] period,
    input  wire       tick_ms,  // one-cycle pulse every millisecond
    output reg        irq,
    output reg        timeout
);

  reg [7:0] remaining;

  always @(posedge clk) begin
    if (rst) begin
      remaining <= 8'd0;
      irq       <= 1'b0;
      timeout   <= 1'b0;
    end else if (wr) begin
      remaining <= period;
      irq       <= 1'b0;
      timeout   <= 1'b0;
    end else if (tick_ms && (remaining != 8'd0) && !timeout) begin
      if (remaining == 8'd1) begin
        remaining <= 8'd0;
        timeout   <= 1'b1;
        irq       <= 1'b1;
      end else begin
        remaining <= remaining - 8'd1;
      end
    end
  end

endmodule

`default_nettype wire
