// ============================================================================
//  control_fv.sv - Formal properties of the control FSM (rtl/control.v)
//
//  The harness checks the documented sequential behaviour of the 9-state FSM
//  (S_FETCH=0, S_OPR=1, S_EXEC=2, S_IRQ=3, S_HLT=4, S_OPR2=5, S_EXEC2=6,
//  S_IN=7, S_DMA_WAIT=8).
//
//  Initialisation: the only assumption is `initial assume (rst)`, i.e. the
//  trace starts with a synchronous reset applied at time 0.  No constraint is
//  placed on the inputs afterwards, so every legal instruction / interrupt
//  sequence is explored.  Clocked assertions are guarded by `f_past_valid`,
//  which suppresses the very first cycle where the sampled state is the
//  unconstrained power-up value (after the reset edge the state is known).
//
//  Observing the internal FSM state: Yosys has no hierarchical references, so
//  `state_obs` / `nstate_obs` are left undriven here.  control.sby flattens
//  the design and then connects them to the flattened `dut.state` and
//  `dut.nstate` wires with `connect -set` (see formal/control.sby).
//
//  Run with `make formal` (SymbiYosys, see formal/control.sby, BMC depth 12).
//  The cover statements at the end are checked by formal/control_cover.sby
//  (mode cover), because SymbiYosys removes $cover cells in bmc/prove mode.
// ============================================================================
`default_nettype none

module control_fv (
    input wire       clk,
    input wire       rst,
    input wire [7:0] instr,
    input wire [7:0] fetched,
    input wire [3:0] xsub,
    input wire [3:0] xlo,
    input wire       dma_done,
    input wire       flag_z,
    input wire       flag_c,
    input wire       flag_n,
    input wire       flag_v,
    input wire       flag_i,
    input wire       irq
);

    // Every DUT output is connected: leaving them dangling would let `prep`
    // optimise the FSM (and the logic under test) away.
    wire       halted;
    wire       ir_ld, opr_ld, pc_as_addr, pc_inc, pc_load;
    wire       rf_we, ram_we, flags_we, out_wr, alu_sh;
    wire [1:0] rf_waddr;
    wire [3:0] alu_op;
    wire       sel_imm, sel_mem, sel_a_rs, sel_one, flags_c_we;
    wire       sp_inc, sp_dec, sp_as_addr, sel_ram_rs;
    wire       pc_from_mem, sel_ram_pc, ind, idx, ext, xop_ld, rf_we2;
    wire       addr_alu, flag_ld, sel_ram_fl, pair16_ld, pair16_hi;
    wire       pc_from_vec, flag_i_set, flag_i_clear;
    wire       flag_save, flag_restore, sel_in, io_op, io_op_fetch;
    wire       dma_start;

    // Filled in after flattening (see control.sby).
    wire [3:0] state_obs;
    wire [3:0] nstate_obs;

    control dut (
        .clk(clk), .rst(rst), .instr(instr), .fetched(fetched), .xsub(xsub),
        .xlo(xlo), .flag_z(flag_z), .flag_c(flag_c), .flag_n(flag_n), .flag_v(flag_v),
        .flag_i(flag_i), .irq(irq),
        .ir_ld(ir_ld), .opr_ld(opr_ld), .pc_as_addr(pc_as_addr),
        .pc_inc(pc_inc), .pc_load(pc_load), .rf_we(rf_we),
        .rf_waddr(rf_waddr), .ram_we(ram_we), .flags_we(flags_we),
        .out_wr(out_wr), .alu_op(alu_op), .alu_sh(alu_sh),
        .sel_imm(sel_imm), .sel_mem(sel_mem), .sel_a_rs(sel_a_rs),
        .sel_one(sel_one), .flags_c_we(flags_c_we), .sp_inc(sp_inc),
        .sp_dec(sp_dec), .sp_as_addr(sp_as_addr), .sel_ram_rs(sel_ram_rs),
        .pc_from_mem(pc_from_mem), .sel_ram_pc(sel_ram_pc), .ind(ind),
        .idx(idx), .ext(ext), .xop_ld(xop_ld), .rf_we2(rf_we2),
        .addr_alu(addr_alu), .flag_ld(flag_ld), .sel_ram_fl(sel_ram_fl),
        .pair16_ld(pair16_ld), .pair16_hi(pair16_hi),
        .pc_from_vec(pc_from_vec), .flag_i_set(flag_i_set),
        .flag_i_clear(flag_i_clear), .flag_save(flag_save),
        .flag_restore(flag_restore), .sel_in(sel_in), .io_op(io_op),
        .io_op_fetch(io_op_fetch), .dma_done(dma_done),
        .halted(halted), .dma_start(dma_start)
    );

    // --- State encodings (mirror rtl/control.v) ---
    localparam [3:0] S_FETCH    = 4'd0;
    localparam [3:0] S_OPR      = 4'd1;
    localparam [3:0] S_EXEC     = 4'd2;
    localparam [3:0] S_IRQ      = 4'd3;
    localparam [3:0] S_HLT      = 4'd4;
    localparam [3:0] S_OPR2     = 4'd5;
    localparam [3:0] S_EXEC2    = 4'd6;
    localparam [3:0] S_IN       = 4'd7;
    localparam [3:0] S_DMA_WAIT = 4'd8;

    // --- Instruction decode helpers (same definitions as the RTL) ---
    wire [3:0] opcode = instr[7:4];
    wire [3:0] fop    = fetched[7:4];
    wire       is_ext = (instr == 8'hFA);
    wire       is_hlt = (instr == 8'hF0);
    wire       is_dma = (instr == 8'hFB);
    wire       is_djnz = (instr == 8'hFD);
    wire       is_in  = (instr == 8'hF9) ||
                        ((opcode == 4'hE) && (instr[1:0] == 2'b01));
    wire       needs_operand =
        (fop == 4'h1) || (fop == 4'h3) || (fop == 4'h4) ||
        (fop == 4'hC) || (fop == 4'hD) ||
        (fetched == 8'hF4) || (fetched == 8'hF5) ||
        (fetched == 8'hF6) || (fetched == 8'hF7) ||
        (fetched == 8'hF8) || (fetched == 8'hF9) ||
        (fetched == 8'hFD) || (fetched == 8'hFA);

    // ---------------------------------------------------------------
    // Trace initialisation: reset is asserted at time 0.
    // ---------------------------------------------------------------
    initial assume (rst);

    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;

    // ===============================================================
    // Combinational invariants (hold for every reachable state and
    // every input).  All eight 3-bit encodings are valid states.
    // ===============================================================

    // halted is exactly "the FSM is in S_HLT".
    always @* if (f_past_valid) assert (halted == (state_obs == S_HLT));

    // Mutually exclusive control outputs (no branch of the RTL enables both).
    always @* if (f_past_valid) assert (!(sp_inc && sp_dec));
    always @* if (f_past_valid) assert (!(pc_inc && pc_load));
    always @* if (f_past_valid) assert (!(ir_ld && opr_ld));
    always @* if (f_past_valid) assert (!(ram_we && rf_we));
    always @* if (f_past_valid) assert (!(pc_from_vec && pc_from_mem));
    always @* if (f_past_valid) assert (!(sel_ram_pc && sel_ram_rs));

    // Outputs are only asserted in the states that use them.
    always @* if (f_past_valid) assert (!ir_ld        || state_obs == S_FETCH);
    always @* if (f_past_valid) assert (!opr_ld       || state_obs == S_OPR || state_obs == S_OPR2);
    always @* if (f_past_valid) assert (!xop_ld       || state_obs == S_OPR);
    always @* if (f_past_valid) assert (!pc_as_addr   || state_obs == S_FETCH ||
                                        state_obs == S_OPR   ||
                                        state_obs == S_OPR2);
    always @* if (f_past_valid) assert (!pc_inc       || state_obs == S_FETCH ||
                                        state_obs == S_OPR   ||
                                        state_obs == S_OPR2);
    always @* if (f_past_valid) assert (!pc_load      || state_obs == S_EXEC ||
                                        state_obs == S_EXEC2 || state_obs == S_IRQ);
    always @* if (f_past_valid) assert (!pc_from_vec  || state_obs == S_IRQ);
    always @* if (f_past_valid) assert (!flag_save    || state_obs == S_IRQ);
    always @* if (f_past_valid) assert (!flag_restore || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!rf_we        || state_obs == S_EXEC || state_obs == S_EXEC2 ||
                                        state_obs == S_IN);
    always @* if (f_past_valid) assert (!rf_we2       || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!sel_in       || state_obs == S_IN);
    always @* if (f_past_valid) assert (!io_op        || state_obs == S_EXEC || state_obs == S_IN);
    always @* if (f_past_valid) assert (!io_op_fetch  || state_obs == S_OPR);
    always @* if (f_past_valid) assert (!ram_we       || state_obs == S_EXEC || state_obs == S_IRQ);
    always @* if (f_past_valid) assert (!sp_dec       || state_obs == S_EXEC || state_obs == S_IRQ);
    always @* if (f_past_valid) assert (!sp_inc       || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!sp_as_addr   || state_obs == S_EXEC || state_obs == S_IRQ);
    always @* if (f_past_valid) assert (!pair16_ld    || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!pair16_hi    || state_obs == S_EXEC2);
    always @* if (f_past_valid) assert (!flag_i_set   || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!flag_ld      || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!out_wr       || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!addr_alu     || state_obs == S_EXEC);
    always @* if (f_past_valid) assert (!ext          || state_obs == S_EXEC || state_obs == S_EXEC2);
    always @* if (f_past_valid) assert (!dma_start    || state_obs == S_EXEC);
    // DJNZ reuses the ALU subtractor: S_EXEC writes B-- (flags in the next
    // cycle), then S_EXEC2 branches on the registered Z flag.
    always @* if (f_past_valid && state_obs == S_EXEC && is_djnz) begin
        assert (rf_we && rf_waddr == 2'b01);
        assert (alu_op == 4'h6 && sel_a_rs && sel_one);
        assert (flags_we && !flags_c_we);
        assert (!pc_load);
    end
    always @* if (f_past_valid && state_obs == S_EXEC2 && is_djnz) begin
        assert (pc_load == !flag_z);
    end

    // While the DMA engine owns the RAM the CPU issues no memory or register
    // operation; it only waits for `dma_done`.
    always @* if (f_past_valid) assert (state_obs != S_DMA_WAIT ||
                      (!ram_we && !rf_we && !rf_we2 && !ir_ld && !opr_ld));

    // ===============================================================
    // Sequential properties.  An immediate assertion inside an
    // `always @(posedge clk)` block samples the pre-edge value, so
    // `$past(x)` refers to the previous cycle and the current
    // `state_obs` is the value produced by the previous edge.
    // ===============================================================
    always @(posedge clk) begin
        if (f_past_valid) begin

            // --- Reset (synchronous, active high) ---
            if ($past(rst)) assert (state_obs == S_FETCH);

            // --- S_HLT stutters until reset ---
            if ($past(state_obs == S_HLT) && !$past(rst))
                assert (state_obs == S_HLT);
            if (state_obs == S_HLT) assert (nstate_obs == S_HLT);
            if (state_obs == S_HLT)
                assert (!ir_ld && !pc_inc && !pc_load && !ram_we && !rf_we);

            // --- Legal transition set from each state (derived from RTL) ---

            // S_FETCH: IRQ only if interrupts are enabled and requested;
            // otherwise OPR when the fetched byte carries an operand, else
            // EXEC.  A DMA transfer cannot be in flight here: the CPU only
            // leaves S_DMA_WAIT after the engine pulses `done`.
            if (state_obs == S_FETCH) begin
                if (flag_i && irq) assert (nstate_obs == S_IRQ);
                else               assert (nstate_obs != S_IRQ);
                if (!(flag_i && irq)) begin
                    if (needs_operand) assert (nstate_obs == S_OPR);
                    else                   assert (nstate_obs == S_EXEC);
                end
            end

            // S_OPR: prefixed LDW/STW (subop 7/8) and the ALU-immediate group
            // (subop F) need a third byte, else EXEC.
            if (state_obs == S_OPR) begin
                if (is_ext && (fop == 4'h7 || fop == 4'h8 || fop == 4'hF))
                    assert (nstate_obs == S_OPR2);
                else
                    assert (nstate_obs == S_EXEC);
            end

            // S_OPR2: always EXEC.
            if (state_obs == S_OPR2) assert (nstate_obs == S_EXEC);

            // S_EXEC: DMA stalls in its wait state, IN goes to its wait state,
            // ADCW/SUBW to EXEC2, HLT stops, otherwise FETCH.
            if (state_obs == S_EXEC) begin
                if (is_dma)
                    assert (nstate_obs == S_DMA_WAIT);
                else if (is_in)
                    assert (nstate_obs == S_IN);
                else if (is_djnz)
                    assert (nstate_obs == S_EXEC2);
                else if (is_ext && (xsub == 4'hC || xsub == 4'hD))
                    assert (nstate_obs == S_EXEC2);
                else if (is_hlt)
                    assert (nstate_obs == S_HLT);
                else
                    assert (nstate_obs == S_FETCH);
                assert (nstate_obs == S_FETCH ||
                        nstate_obs == S_HLT   ||
                        nstate_obs == S_EXEC2 ||
                        nstate_obs == S_IN    ||
                        nstate_obs == S_DMA_WAIT);
            end

            // S_DMA_WAIT: stays there until the engine pulses `dma_done`.
            if (state_obs == S_DMA_WAIT) begin
                if (dma_done) assert (nstate_obs == S_FETCH);
                else          assert (nstate_obs == S_DMA_WAIT);
            end

            // S_IN: always FETCH, captures in_data and writes rd.
            if (state_obs == S_IN) begin
                assert (nstate_obs == S_FETCH);
                assert (sel_in && rf_we);
                if (instr == 8'hF9) assert (io_op && ind);
            end

            // S_EXEC2: always FETCH.
            if (state_obs == S_EXEC2) assert (nstate_obs == S_FETCH);

            // S_IRQ: always FETCH and performs the interrupt entry actions.
            if (state_obs == S_IRQ) begin
                assert (nstate_obs == S_FETCH);
                assert (ram_we && sp_dec && !sp_inc);
                assert (pc_load && pc_from_vec);
                assert (flag_i_clear && flag_save);
            end

            // S_IRQ is only ever produced by S_FETCH with flag_i && irq:
            // no other state is allowed to request the interrupt cycle.
            if (state_obs != S_FETCH) assert (nstate_obs != S_IRQ);
        end
    end

    // ===============================================================
    // Covers: reachable states and transitions. They are checked by
    // control_cover.sby, because BMC removes $cover cells.
    // ===============================================================
    always @(posedge clk) begin
        if (f_past_valid && state_obs == S_FETCH) cover (1'b1);
        if (f_past_valid && state_obs == S_OPR) cover (1'b1);
        if (f_past_valid && state_obs == S_OPR2) cover (1'b1);
        if (f_past_valid && state_obs == S_EXEC) cover (1'b1);
        if (f_past_valid && state_obs == S_EXEC2) cover (1'b1);
        if (f_past_valid && state_obs == S_IN) cover (1'b1);
        if (f_past_valid && state_obs == S_DMA_WAIT) cover (1'b1);
        if (f_past_valid && state_obs == S_IRQ) cover (1'b1);
        if (f_past_valid && state_obs == S_HLT) cover (1'b1);

        // Interesting transitions.
        if (f_past_valid && state_obs == S_FETCH && nstate_obs == S_OPR)
            cover (1'b1);
        if (f_past_valid && state_obs == S_OPR   && nstate_obs == S_EXEC)
            cover (1'b1);
        if (f_past_valid && state_obs == S_EXEC  && nstate_obs == S_FETCH)
            cover (1'b1);
        if (f_past_valid && state_obs == S_FETCH && nstate_obs == S_IRQ && flag_i && irq)
            cover (1'b1);
        if (f_past_valid && state_obs == S_IRQ   && nstate_obs == S_FETCH)
            cover (1'b1);
        if (f_past_valid && state_obs == S_EXEC  && nstate_obs == S_EXEC2)
            cover (1'b1);
        if (f_past_valid && state_obs == S_EXEC  && nstate_obs == S_IN)
            cover (1'b1);
        if (f_past_valid && state_obs == S_IN    && nstate_obs == S_FETCH)
            cover (1'b1);
        if (f_past_valid && state_obs == S_EXEC  && nstate_obs == S_HLT)
            cover (1'b1);
        if (f_past_valid && state_obs == S_EXEC  && nstate_obs == S_DMA_WAIT)
            cover (1'b1);
        if (f_past_valid && state_obs == S_DMA_WAIT && nstate_obs == S_FETCH)
            cover (1'b1);

        // A stack operation (PUSH rs or CALL) in S_EXEC.
        if (f_past_valid && state_obs == S_EXEC && ram_we && sp_dec && sp_as_addr &&
               (opcode == 4'h0 ? (instr[3:2] == 2'b10) : sel_ram_pc))
            cover (1'b1);
    end

endmodule

`default_nettype wire
