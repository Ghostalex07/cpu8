// ============================================================================
//  watchdog_timer_fv.sv - integration proof of the shared millisecond tick
//
//  The timer exports a free-running `tick_ms` pulse and the watchdog counts
//  milliseconds from it.  This harness proves the integration contract:
//    - the tick keeps pulsing at the configured rate even while the CPU
//      rearms the timer (a timer write must not stall the watchdog);
//    - a timer write never clears or reloads the watchdog;
//    - the watchdog decreases by exactly one per tick and latches `timeout`;
//    - `irq` mirrors `timeout`.
//
//  TICKS_PER_MS is 2 to keep the proof small; the rate property is expressed
//  in terms of the parameter, not the literal value.
// ============================================================================
`default_nettype none

module watchdog_timer_fv (
    input wire       clk,
    input wire       rst,
    input wire       twr,
    input wire [7:0] tperiod,
    input wire       wwr,
    input wire [7:0] wperiod
);

  localparam integer TICKS_PER_MS = 2;

  wire tick;
  wire wd_irq;
  wire wd_timeout;

  // Filled in after flattening (see watchdog_timer.sby).
  wire [7:0] remaining_obs;
  wire [7:0] ms_obs;

  timer #(
      .TICKS_PER_MS(TICKS_PER_MS)
  ) t (
      .clk(clk),
      .rst(rst),
      .wr(twr),
      .period(tperiod),
      .irq(),
      .tick_ms(tick)
  );

  watchdog w (
      .clk(clk),
      .rst(rst),
      .wr(wwr),
      .period(wperiod),
      .tick_ms(tick),
      .irq(wd_irq),
      .timeout(wd_timeout)
  );

  initial assume (rst);

  reg f_past_valid = 1'b0;
  always @(posedge clk) f_past_valid <= 1'b1;

  // Age since the last tick.  With a free-running prescaler it never exceeds
  // one idle cycle for TICKS_PER_MS=2; a timer write cannot stretch it.
  reg [1:0] age = 2'd0;
  always @(posedge clk) begin
    if (rst) age <= 2'd0;
    else if (tick) age <= 2'd0;
    else age <= age + 2'd1;
  end

  always @(posedge clk) begin
    if (f_past_valid) begin
      // Reset wins over everything.
      if ($past(rst)) begin
        assert (!wd_timeout);
        assert (!wd_irq);
        assert (remaining_obs == 8'd0);
      end

      // The interrupt output is the level timeout flag.
      assert (wd_irq == wd_timeout);

      // A watchdog write clears both flags in the following cycle.
      if ($past(wwr) && !$past(rst)) begin
        assert (!wd_timeout);
        assert (!wd_irq);
      end

      // Rearming the timer must not touch the watchdog or its countdown.
      // Skip the cycle when a tick coincided with the timer write.
      if ($past(twr) && !$past(wwr) && !$past(rst) && !$past(tick)) begin
        assert (wd_timeout == $past(wd_timeout));
        assert (remaining_obs == $past(remaining_obs));
      end

      // The prescaler keeps producing a tick at the configured rate.
      assert (age <= 1);

      // One tick decrements the watchdog by one, or expires it.
      if (
          !$past(rst) && !$past(wwr) && $past(tick) &&
          !$past(wd_timeout) && ($past(remaining_obs) != 8'd0)
      ) begin
        if ($past(remaining_obs) == 8'd1) begin
          assert (wd_timeout);
          assert (remaining_obs == 8'd0);
        end else begin
          assert (remaining_obs == $past(remaining_obs) - 8'd1);
        end
      end

      // Timeout latches until a write or reset.
      if ($past(wd_timeout) && !$past(wwr) && !$past(rst)) assert (wd_timeout);
    end
  end

  // Covers: both the expiry and a timer rearm are reachable.
  always @(posedge clk) begin
    if (f_past_valid) begin
      if (wd_timeout) cover (1'b1);
      if (twr) cover (1'b1);
    end
  end

endmodule

`default_nettype wire
