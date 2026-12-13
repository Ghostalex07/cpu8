// ============================================================================
//  timer.v - Programmable millisecond timer with a level interrupt
//
//  The period is written by the CPU as a number of milliseconds (1..255, 0
//  disables the timer and clears the interrupt).  Every period the timer sets
//  `irq` high and reloads; the interrupt stays high until the CPU writes the
//  timer port again (normally the handler re-arms it), which also clears it.
//  That level behaviour matches the CPU's IRQ input: the core samples it at
//  instruction boundaries and clears flag I when the interrupt is taken.
//
//  The millisecond prescaler is free-running and exported as `tick_ms`, a
//  one-cycle pulse every TICKS_PER_MS clocks.  Other peripherals (the watchdog)
//  reuse it instead of instantiating a second prescaler.  `wr` resets the
//  millisecond counter but not the prescaler, so sharing it cannot stall the
//  watchdog when the CPU rearms the timer.  Because the phase is not reset, the
//  first interval after a write discards one tick and can be up to one
//  millisecond longer than the programmed period; later periods are exact.
//
//  `TICKS_PER_MS` is CLK_HZ / 1000; it is a parameter so the testbench can use
//  a handful of clocks per millisecond instead of 12000.
// ============================================================================
`timescale 1ns / 1ps
`default_nettype none

module timer #(
    parameter integer TICKS_PER_MS = 12_000  // clock cycles in one millisecond
) (
    input  wire       clk,
    input  wire       rst,     // synchronous reset, active high
    input  wire       wr,      // one-cycle pulse: new period (0 disables)
    input  wire [7:0] period,  // period in milliseconds
    output reg        irq,     // level interrupt request
    output wire       tick_ms  // one-cycle pulse every millisecond
);

  localparam integer CNT_W = (TICKS_PER_MS > 1) ? $clog2(TICKS_PER_MS) : 1;
  /* verilator lint_off WIDTH */
  localparam [CNT_W-1:0] RELOAD = TICKS_PER_MS - 1;
  /* verilator lint_on WIDTH */

  reg [7:0] period_r;
  reg [7:0] ms;
  reg [CNT_W-1:0] tick;
  reg first_tick;

  assign tick_ms = (tick == RELOAD);

  always @(posedge clk) begin
    if (rst) begin
      period_r   <= 8'd0;
      ms         <= 8'd0;
      tick       <= {CNT_W{1'b0}};
      first_tick <= 1'b1;
      irq        <= 1'b0;
    end else begin
      // Free-running millisecond prescaler.
      if (tick == RELOAD) tick <= {CNT_W{1'b0}};
      else tick <= tick + 1'b1;

      if (wr) begin
        period_r   <= period;
        ms         <= 8'd0;
        first_tick <= 1'b1;
        irq        <= 1'b0;
      end else if ((period_r != 8'd0) && (tick == RELOAD)) begin
        if (first_tick) begin
          // Discard the fractional millisecond left by the previous period, so
          // a rearm never produces a too-short first interval.
          first_tick <= 1'b0;
        end else if (ms == period_r - 8'd1) begin
          ms  <= 8'd0;
          irq <= 1'b1;  // one period elapsed: request the interrupt
        end else begin
          ms <= ms + 8'd1;
        end
      end
    end
  end

endmodule

`default_nettype wire
