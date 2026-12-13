"""Tests for the cpu8 assembler (``asm/assembler.py``).

They are run with ``pytest`` from the project root or from ``asm/``:

    python3 -m pytest asm/test_assembler.py -v

It covers the encoding according to ``docs/ISA.md``, the verification of the
demo programs (byte by byte against the committed ``.hex`` files) and the edge
cases that were fixed: label/register collision in indirect LD/ST, UTF-8 BOM,
CRLF, the line of the overflow error, signed literals, etc.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Allows ``import assembler`` even if pytest does not add asm/ to sys.path.
_ASM_DIR = Path(__file__).resolve().parent
if str(_ASM_DIR) not in sys.path:
    sys.path.insert(0, str(_ASM_DIR))

import assembler

PROGRAMS_DIR = _ASM_DIR.parent / "programs"
DEMOS = sorted(p.stem for p in PROGRAMS_DIR.glob("*.asm"))


def asm(src: str, base_dir: Path | None = None) -> list[int]:
    """Assembles and returns the list of bytes (raises AssemblerError on failure)."""
    salida, _etiquetas, _listado = assembler.ensamblar(src, base_dir=base_dir)
    return salida


def leer_hex(path: Path) -> list[int]:
    return [int(line, 16) for line in path.read_text().split()]


# ---------------------------------------------------------------------------
#  Demo program verification (byte-by-byte regression)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nombre", DEMOS)
def test_programa_demo_es_byte_identico_al_hex(nombre: str) -> None:
    fuente = (PROGRAMS_DIR / f"{nombre}.asm").read_text()
    esperado = leer_hex(PROGRAMS_DIR / f"{nombre}.hex")
    assert asm(fuente, PROGRAMS_DIR) == esperado


# ---------------------------------------------------------------------------
#  Basic encoding (docs/ISA.md §3)
# ---------------------------------------------------------------------------


def test_nop_es_mov_a_a() -> None:
    assert asm("NOP") == [0x20]
    assert asm("MOV A, A") == [0x20]


def test_ldi_y_alu() -> None:
    assert asm("LDI A, 5") == [0x10, 0x05]
    assert asm("LDI B, 3") == [0x14, 0x03]
    assert asm("ADD A, B") == [0x51]
    assert asm("SUB A, B") == [0x61]
    assert asm("CMP A, D") == [0xA3]
    assert asm("AND C, D") == [0x7B]
    assert asm("OR  C, D") == [0x8B]
    assert asm("XOR C, D") == [0x9B]


def test_shift_inc_dec_push_pop_out() -> None:
    assert asm("SHL A") == [0xB0]
    assert asm("SHR D") == [0xBD]
    assert asm("INC A") == [0x00]
    assert asm("DEC A") == [0x04]
    assert asm("PUSH B") == [0x09]
    assert asm("POP  C") == [0x0E]
    assert asm("OUT A") == [0xE0]
    assert asm("OUT C") == [0xE8]


def test_sistema_hlt_ret_ei_di() -> None:
    assert asm("HLT") == [0xF0]
    assert asm("RET") == [0xF1]
    assert asm("EI") == [0xF2]
    assert asm("DI") == [0xF3]


def test_jmp_call_jcc() -> None:
    # JMP = 0xC0 + a; CALL = 0xC1 + a; Jcc = 0xD0|cc + a (rd reserved 00).
    assert asm("JMP 0x10") == [0xC0, 0x10]
    assert asm("CALL 0x10") == [0xC1, 0x10]
    assert asm("JZ  0x10") == [0xD0, 0x10]
    assert asm("JNZ 0x10") == [0xD1, 0x10]
    assert asm("JC  0x10") == [0xD2, 0x10]
    assert asm("JNC 0x10") == [0xD3, 0x10]


def test_aliases_jhs_jlo() -> None:
    # ISA §4: JHS = JC (cc=10), JLO = JNC (cc=11).
    assert asm("JHS 0x10") == asm("JC  0x10") == [0xD2, 0x10]
    assert asm("JLO 0x10") == asm("JNC 0x10") == [0xD3, 0x10]


# ---------------------------------------------------------------------------
#  Direct and indirect LD/ST
# ---------------------------------------------------------------------------


def test_ld_st_directos_con_y_sin_corchetes() -> None:
    assert asm("LD A, [0x20]") == [0x30, 0x20]
    assert asm("LD A, 0x20") == [0x30, 0x20]
    assert asm("ST A, [0x20]") == [0x40, 0x20]
    assert asm("ST A, 0x20") == [0x40, 0x20]


def test_ld_st_indirectos() -> None:
    assert asm("LD A, [B]") == [0xF4, 0x01]
    assert asm("ST A, [B]") == [0xF5, 0x01]
    assert asm("LD D, [C]") == [0xF4, (0b11 << 2) | 0b10]
    assert asm("ST D, [C]") == [0xF5, (0b11 << 2) | 0b10]


def test_indirecto_tiene_tamano_2_bytes() -> None:
    # An indirect pushes the next label 2 bytes further, not 1.
    assert asm("LD A, [B]\nfin:\nHLT") == [0xF4, 0x01, 0xF0]


def test_etiqueta_nombrada_como_registro_minuscula_es_directa() -> None:
    # Collision: 'b' is a label (case-sensitive); 'B' would be the register.
    # With 'b:' defined, [b] is a direct access to its address.
    src = "b:\nLDI A, 1\nLD A, [b]"
    assert asm(src) == [0x10, 0x01, 0x30, 0x00]  # 0x00 = address of 'b'


def test_etiqueta_mayuscula_colisiona_y_gana_la_etiqueta() -> None:
    src = "B:\nLDI A, 1\nLD A, [B]"
    assert asm(src) == [0x10, 0x01, 0x30, 0x00]


def test_sin_colision_el_registro_manda() -> None:
    # If the label 'B' does not exist, [D] is still indirect by register.
    assert asm("LDI A, 1\nLD A, [D]") == [0x10, 0x01, 0xF4, 0x03]


# ---------------------------------------------------------------------------
#  §6 extensions: immediates, indexed and signed jumps
# ---------------------------------------------------------------------------


def test_inmediatos_aldi_subi_cmpi() -> None:
    # Page 0x1 with the sub-operation in the rs field: 00 LDI, 01 ADDI,
    # 10 SUBI, 11 CMPI.  Byte1 = 0x10 | (rd<<2) | subop; byte2 = immediate.
    assert asm("LDI  A, 5") == [0x10, 0x05]
    assert asm("ADDI A, 5") == [0x11, 0x05]
    assert asm("SUBI B, 6") == [0x16, 0x06]
    assert asm("CMPI C, 7") == [0x1B, 0x07]
    assert asm("CMPI D, 0") == [0x1F, 0x00]


def test_inmediato_es_2_bytes_y_desplaza_etiquetas() -> None:
    assert asm("ADDI A, 1\nfin:\nHLT") == [0x11, 0x01, 0xF0]


def test_indexado_ld_st() -> None:
    # LD/ST rd,[rs+off]: opcode 0x3/0x4, base in rs (B/C/D), off in the 2nd byte.
    assert asm("LD A, [B+3]") == [0x31, 0x03]
    assert asm("ST A, [B+3]") == [0x41, 0x03]
    assert asm("LD D, [C+1]") == [0x3E, 0x01]
    assert asm("ST D, [D+0]") == [0x4F, 0x00]


def test_indexado_desplazamiento_negativo() -> None:
    assert asm("LD A, [B-1]") == [0x31, 0xFF]


def test_indexado_desplazamiento_etiqueta() -> None:
    # The base is a register and the displacement a label.
    src = "tabla:\nLD A, [B+tabla]"
    assert asm(src) == [0x31, 0x00]


def test_indexado_con_base_a_es_error() -> None:
    # rs=00 encodes the absolute mode, so base A is not available.
    with pytest.raises(assembler.AssemblerError, match="base B, C or D"):
        asm("LD A, [A+1]")


def test_indexado_no_confunde_con_indirecto() -> None:
    # [B] is still indirect (0xF4); [B+0] is indexed with off=0.
    assert asm("LD A, [B]") == [0xF4, 0x01]
    assert asm("LD A, [B+0]") == [0x31, 0x00]


def test_saltos_con_signo_y_estado() -> None:
    # Family in the rd field of the Jcc: 00 unsigned, 01 signed, 10 status.
    assert asm("JLT fin\nfin:\nHLT") == [0xD4, 0x02, 0xF0]
    assert asm("JGE fin\nfin:\nHLT") == [0xD5, 0x02, 0xF0]
    assert asm("JLE fin\nfin:\nHLT") == [0xD6, 0x02, 0xF0]
    assert asm("JGT fin\nfin:\nHLT") == [0xD7, 0x02, 0xF0]
    assert asm("JVS fin\nfin:\nHLT") == [0xD8, 0x02, 0xF0]
    assert asm("JVC fin\nfin:\nHLT") == [0xD9, 0x02, 0xF0]
    assert asm("JMI fin\nfin:\nHLT") == [0xDA, 0x02, 0xF0]
    assert asm("JPL fin\nfin:\nHLT") == [0xDB, 0x02, 0xF0]


def test_saltos_sin_signo_siguen_igual() -> None:
    # Backward compatibility: JZ/JNZ/JC/JNC/(JHS/JLO) do not change byte.
    assert asm("JZ fin\nfin:\nHLT") == [0xD0, 0x02, 0xF0]
    assert asm("JNZ fin\nfin:\nHLT") == [0xD1, 0x02, 0xF0]
    assert asm("JC fin\nfin:\nHLT") == [0xD2, 0x02, 0xF0]
    assert asm("JNC fin\nfin:\nHLT") == [0xD3, 0x02, 0xF0]
    assert asm("JHS fin\nfin:\nHLT") == [0xD2, 0x02, 0xF0]
    assert asm("JLO fin\nfin:\nHLT") == [0xD3, 0x02, 0xF0]


# ---------------------------------------------------------------------------
#  MUL / DIV (group 0xF, Phase 9)
# ---------------------------------------------------------------------------


def test_mul_div_encoding() -> None:
    # byte1 = 0xF6 (MUL) / 0xF7 (DIV); byte2 = (rd<<2)|rs.
    assert asm("MUL A, B") == [0xF6, 0x01]
    assert asm("MUL D, C") == [0xF6, 0x0E]
    assert asm("DIV A, B") == [0xF7, 0x01]
    assert asm("DIV B, D") == [0xF7, 0x07]
    assert asm("MUL A, A") == [0xF6, 0x00]


def test_mul_div_son_2_bytes_y_desplazan_etiquetas() -> None:
    assert asm("MUL A, A\nfin:\nHLT") == [0xF6, 0x00, 0xF0]
    assert asm("DIV A, A\nfin:\nHLT") == [0xF7, 0x00, 0xF0]


def test_mul_div_exigen_dos_operandos() -> None:
    with pytest.raises(assembler.AssemblerError, match="2 operand"):
        asm("MUL A")
    with pytest.raises(assembler.AssemblerError, match="2 operand"):
        asm("DIV A, B, C")


# ---------------------------------------------------------------------------
#  Ported IN / OUT (group 0xF, Phase 9)
# ---------------------------------------------------------------------------


def test_out_registro_sigue_igual() -> None:
    # Backward compatibility: OUT rd (1 byte) does not change.
    assert asm("OUT A") == [0xE0]
    assert asm("OUT D") == [0xEC]


def test_in_registro_encoding() -> None:
    # IN rd = 0xE0|(rd<<2)|01 (port 0).
    assert asm("IN A") == [0xE1]
    assert asm("IN D") == [0xED]


def test_out_ported_encoding() -> None:
    # OUT n,rd -> 0xF8, (rd<<2)|n.
    assert asm("OUT 1, A") == [0xF8, 0x01]
    assert asm("OUT 2, B") == [0xF8, 0x06]
    assert asm("OUT 3, D") == [0xF8, 0x0F]
    assert asm("OUT 0, C") == [0xF8, 0x08]


def test_in_ported_encoding() -> None:
    assert asm("IN 3, D") == [0xF9, 0x0F]
    assert asm("IN 1, A") == [0xF9, 0x01]


def test_out_in_ported_son_2_bytes() -> None:
    assert asm("OUT 1, A\nfin:\nHLT") == [0xF8, 0x01, 0xF0]
    assert asm("IN 2, D\nfin:\nHLT") == [0xF9, 0x0E, 0xF0]


def test_puerto_fuera_de_rango_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="out of range"):
        asm("OUT 4, A")


def test_out_in_numero_de_operandos() -> None:
    with pytest.raises(assembler.AssemblerError, match="1 or 2 operand"):
        asm("IN A, B, C")


# ---------------------------------------------------------------------------
#  Numeric literals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("literal", "valor"),
    [
        ("0", 0x00),
        ("7", 0x07),
        ("255", 0xFF),
        ("007", 0x07),
        ("$20", 0x20),
        ("$FF", 0xFF),
        ("0x20", 0x20),
        ("0X2A", 0x2A),
        ("0b1010", 0x0A),
        ("0B1111", 0x0F),
        ("-1", 0xFF),
        ("-128", 0x80),
        ("+5", 0x05),
    ],
)
def test_literal_numerico(literal: str, valor: int) -> None:
    assert asm(f"LDI A, {literal}") == [0x10, valor]


@pytest.mark.parametrize("literal", ["256", "-129", "0x100", "$100", "0b111111111"])
def test_literal_fuera_de_rango(literal: str) -> None:
    with pytest.raises(assembler.AssemblerError, match="out of range"):
        asm(f"LDI A, {literal}")


@pytest.mark.parametrize("literal", ["$", "0x", "0b2", "abc", "0xZZ"])
def test_literal_no_valido(literal: str) -> None:
    with pytest.raises(assembler.AssemblerError):
        asm(f"LDI A, {literal}")


# ---------------------------------------------------------------------------
#  Line parsing
# ---------------------------------------------------------------------------


def test_linea_solo_etiqueta_y_comentarios() -> None:
    src = "\n; comment\nfoo:      ; label only\n    HLT\n"
    salida, etiquetas, _ = assembler.ensamblar(src)
    assert salida == [0xF0]
    assert etiquetas == {"foo": 0}


def test_comentario_tras_instruccion() -> None:
    assert asm("LDI A, 1 ; load one\nOUT A") == [0x10, 0x01, 0xE0]


def test_tabs_y_espacios_indiferentes() -> None:
    assert asm("\tLDI\tA,\t1\n") == [0x10, 0x01]


def test_mnemonicos_y_registros_insensibles_a_mayusculas() -> None:
    assert asm("ldi a, 5") == asm("LDI A, 5") == [0x10, 0x05]


def test_etiquetas_son_sensibles_a_mayusculas() -> None:
    src = "Loop: HLT\nJMP Loop"  # 'Loop' defined, 'Loop' referenced
    assert asm(src) == [0xF0, 0xC0, 0x00]
    with pytest.raises(assembler.AssemblerError, match="undefined"):
        asm("Loop: HLT\nJMP loop")


# ---------------------------------------------------------------------------
#  Labels: forward references and errors
# ---------------------------------------------------------------------------


def test_referencia_hacia_adelante() -> None:
    # JMP(2B)@0, NOP(1B)@2, fin@3.
    assert asm("JMP fin\nNOP\nfin: HLT") == [0xC0, 0x03, 0x20, 0xF0]


def test_etiqueta_duplicada() -> None:
    with pytest.raises(assembler.AssemblerError, match="duplicated"):
        asm("x: HLT\nx: HLT")


def test_etiqueta_no_definida_linea_correcta() -> None:
    with pytest.raises(assembler.AssemblerError, match=r"line 3:.*undefined"):
        asm("\n\nJMP nope")


def test_registro_invalido_linea_correcta() -> None:
    with pytest.raises(assembler.AssemblerError, match=r"line 2: unknown register 'X'"):
        asm("\nMOV A, X")


def test_numero_de_operandos_incorrecto() -> None:
    with pytest.raises(assembler.AssemblerError, match="operand"):
        asm("MOV A")
    with pytest.raises(assembler.AssemblerError, match="operand"):
        asm("NOP A")
    with pytest.raises(assembler.AssemblerError, match="unknown mnemonic"):
        asm("FOO A")


# ---------------------------------------------------------------------------
#  Directives (.org, .db, .equ)
# ---------------------------------------------------------------------------


def test_equ_constante_reutilizable() -> None:
    assert asm(".equ SIZE, 5\nLDI A, SIZE\nHLT") == [0x10, 0x05, 0xF0]
    # The constant can be defined after being used (prior pass 0).
    assert asm("LDI A, N\n.equ N, 7\nHLT") == [0x10, 0x07, 0xF0]


def test_equ_encadenada() -> None:
    assert asm(".equ BASE, 0x10\n.equ TOPE, BASE\nLDI A, TOPE") == [0x10, 0x10]


def test_equ_admite_16_bits_y_expresiones() -> None:
    assert asm(".equ BIG, 0x1234\n.dw BIG") == [0x34, 0x12]
    assert asm(".equ END, 0x10+3\nLDI A, END") == [0x10, 0x13]
    assert asm(".equ BASE, 0x20\n.equ TOPE, BASE+2\n.dw TOPE") == [0x22, 0x00]


def test_equ_16_bits_no_se_trunca_en_un_contexto_de_8_bits() -> None:
    with pytest.raises(assembler.AssemblerError, match=r"out of range.*BIG"):
        asm(".equ BIG, 0x1234\nLDI A, BIG")


def test_expresion_en_direccion_indexada() -> None:
    # LD A,[tab+1]: tab = 3, so the address is 4.
    assert asm("LD A, [tab+1]\nHLT\ntab: .db 1, 2") == [0x30, 0x04, 0xF0, 0x01, 0x02]
    assert asm("LD A, [B+3+2]") == [0x31, 0x05]
    assert asm("LD A, [B-3]") == [0x31, 0xFD]


def test_expresion_de_8_bits_fuera_de_rango_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match=r"0\.\.255.*0x1234\+3"):
        asm("LD A, [0x1234+3]")


def test_expresion_mal_formada_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="invalid expression"):
        asm("LDI A, 1+*2\n")


def test_org_admite_una_expresion() -> None:
    assert asm(".org 3+1\nHLT") == [0x00, 0x00, 0x00, 0x00, 0xF0]


def test_equ_duplicada_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="duplicated constant"):
        asm(".equ X, 1\n.equ X, 2\nHLT")


def test_org_rellena_con_ceros() -> None:
    assert asm("LDI A, 1\n.org 0x04\nHLT") == [0x10, 0x01, 0x00, 0x00, 0xF0]


def test_org_etiqueta_siguiente() -> None:
    # The label after .org takes the fixed address.
    assert asm(".org 0x08\nfin:\nHLT\nJMP fin") == ([0x00] * 8 + [0xF0, 0xC0, 0x08])


def test_org_retrocede_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="backwards"):
        asm("LDI A, 1\n.org 0x00\nHLT")


def test_la_imagen_no_puede_invadir_la_pila() -> None:
    # SP starts at 0xF0 and grows down: leave room for at least 16 stack bytes.
    with pytest.raises(assembler.AssemblerError, match="stack starts at 0xF0"):
        asm(".org 0xE0\n.db 0xAA")


def test_la_imagen_puede_llegar_al_limite_de_la_pila() -> None:
    assert asm(".org 0xDF\n.db 0xAA") == [0x00] * 0xDF + [0xAA]


def test_nostack_permite_usar_la_zona_de_la_pila() -> None:
    assert asm(".nostack\n.org 0xF0\n.db 0xAA") == [0x00] * 0xF0 + [0xAA]
    assert asm(".NOSTACK\n.org 0xFE\nLDI A, 0x2A") == ([0x00] * 0xFE + [0x10, 0x2A])


def test_nostack_no_admite_operandos() -> None:
    with pytest.raises(assembler.AssemblerError, match="takes no arguments"):
        asm(".nostack 1\nHLT")


def test_una_instruccion_que_invade_la_pila_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="stack"):
        asm(".org 0xDF\nLDI A, 1")


def test_db_numeros_y_bases() -> None:
    assert asm(".db 1, 2, 0xFF, 0b1010, $20, -1\nHLT") == (
        [0x01, 0x02, 0xFF, 0x0A, 0x20, 0xFF, 0xF0]
    )


def test_db_cadena_ascii_con_escapes() -> None:
    assert asm('.db "Hi\\n", 0') == [0x48, 0x69, 0x0A, 0x00]


def test_db_cadena_con_comas_y_comillas() -> None:
    # Commas inside the string do not separate fields, and \" is allowed inside.
    assert asm('.db "a,b", "c"') == [0x61, 0x2C, 0x62, 0x63]
    assert asm('.db "x\\"y"') == [0x78, 0x22, 0x79]


def test_db_etiqueta_hacia_adelante() -> None:
    # .db (1 byte) at 0, HLT at 1, label 'tab' at 2.
    assert asm(".db tab\nHLT\ntab: .db 0x99") == [0x02, 0xF0, 0x99]


def test_db_con_etiqueta_en_la_misma_linea() -> None:
    assert asm("tab: .db 7, 8\nLD A, [tab]") == [0x07, 0x08, 0x30, 0x00]


def test_dw_emite_palabras_en_little_endian() -> None:
    assert asm(".dw 0x1234, 0xABCD\nHLT") == [0x34, 0x12, 0xCD, 0xAB, 0xF0]


def test_dw_cuenta_2_bytes_por_item_en_el_pase_1() -> None:
    # .dw (2 bytes) at 0, HLT at 2 and label 'tab' at 3.
    assert asm(".dw 0x1234\nHLT\ntab: .db 0x99") == [0x34, 0x12, 0xF0, 0x99]


def test_dw_referencia_hacia_adelante_a_etiqueta() -> None:
    assert asm(".dw tab\nHLT\ntab: .db 0x99") == [0x03, 0x00, 0xF0, 0x99]


def test_dw_negativo_y_constante() -> None:
    assert asm(".equ K, 7\n.dw -1, K") == [0xFF, 0xFF, 0x07, 0x00]


def test_dw_fuera_de_rango_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="0..65535"):
        asm(".dw 0x10000")


def test_dw_no_acepta_cadenas() -> None:
    with pytest.raises(assembler.AssemblerError, match="strings"):
        asm('.dw "Hi"')


def test_directiva_minuscula_y_mayuscula() -> None:
    assert asm(".equ x, 3\nldi a, x") == [0x10, 0x03]
    assert asm(".DB 9") == [0x09]


def test_escape_no_valido_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="invalid escape"):
        asm('.db "\\q"')


def test_org_fuera_de_rango_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="out of range"):
        asm(".org 0x100\nHLT")


# ---------------------------------------------------------------------------
#  File edge cases
# ---------------------------------------------------------------------------


def test_bom_utf8_al_inicio() -> None:
    assert asm("\ufeffLDI A, 1\nOUT A") == [0x10, 0x01, 0xE0]


def test_crlf() -> None:
    assert asm("LDI A, 1\r\nHLT\r\n") == [0x10, 0x01, 0xF0]


def test_fuente_vacio() -> None:
    assert asm("") == []
    assert asm("\n; only comments\n   \n") == []


def test_una_imagen_de_256_bytes_invade_la_pila() -> None:
    # 256 bytes reach 0xFF, inside the stack area: the stack check fires long
    # before the architectural 256-byte limit.
    with pytest.raises(assembler.AssemblerError, match="stack"):
        asm("\n".join("NOP" for _ in range(256)))


def test_extraer_linea_del_error_de_desbordamiento() -> None:
    # 256 NOP fit; the 257th overflows at line 257 (not at len(lineas)).
    src = "\n".join("NOP" for _ in range(257))
    with pytest.raises(assembler.AssemblerError) as exc:
        asm(src)
    assert "line 257" in str(exc.value)
    assert "maximum is 256" in str(exc.value)


def test_linea_de_desbordamiento_ignora_comentarios_previos() -> None:
    # 40 comment lines + 257 NOP: the overflow happens at line 297.
    src = "; c\n" * 40 + "\n".join("NOP" for _ in range(257))
    with pytest.raises(assembler.AssemblerError) as exc:
        asm(src)
    assert "line 297" in str(exc.value)


def test_reti_sin_operandos() -> None:
    # RETI is a prefixed instruction without operands: 0xFA 0xE0.
    assert asm("RETI") == [0xFA, 0xE0]


# ---------------------------------------------------------------------------
#  Command-line interface
# ---------------------------------------------------------------------------


def test_salida_por_defecto() -> None:
    assert assembler._fichero_salida_por_defecto("a/b/prog.asm") == "a/b/prog.hex"
    assert assembler._fichero_salida_por_defecto("PROG.ASM") == "PROG.hex"
    assert assembler._fichero_salida_por_defecto("prog") == "prog.hex"


def test_main_escribe_hex_y_devuelve_cero(tmp_path: Path) -> None:
    fuente = tmp_path / "p.asm"
    fuente.write_text("LDI A, 5\nOUT A\nHLT\n")
    salida = tmp_path / "p.hex"
    rc = assembler.main([str(fuente), "-o", str(salida)])
    assert rc == 0
    assert leer_hex(salida) == [0x10, 0x05, 0xE0, 0xF0]


def test_main_escribe_la_tabla_de_simbolos(tmp_path: Path) -> None:
    fuente = tmp_path / "p.asm"
    fuente.write_text(".equ BASE, 0x10\nstart:\nLDI A, BASE\nfin: HLT\n")
    salida = tmp_path / "p.hex"
    simbolos = tmp_path / "p.sym"
    rc = assembler.main([str(fuente), "-o", str(salida), "--symbols", str(simbolos)])
    assert rc == 0
    assert simbolos.read_text().splitlines() == ["start=0x00", "fin=0x02"]


def test_main_devuelve_uno_con_error(tmp_path: Path) -> None:
    fuente = tmp_path / "p.asm"
    fuente.write_text("JMP nope\n")
    rc = assembler.main([str(fuente), "-o", str(tmp_path / "p.hex")])
    assert rc == 1


def test_main_muestra_la_linea_y_borra_el_hex_viejo(tmp_path: Path, capsys) -> None:
    fuente = tmp_path / "p.asm"
    fuente.write_text("LDI A, 1\nLDI A, [0x1234+3]\n")
    salida = tmp_path / "p.hex"
    salida.write_text("VIEJO\n")
    rc = assembler.main([str(fuente), "-o", str(salida)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "line 2" in err
    assert "2 | LDI A, [0x1234+3]" in err
    assert not salida.exists()


def test_una_etiqueta_no_puede_tapar_una_constante() -> None:
    # Pass 0 builds the constants and pass 1 the labels; a shared name would
    # silently resolve to the label in pass 2.
    with pytest.raises(assembler.AssemblerError, match="collides with a constant"):
        asm(".equ K, 5\nK: HLT\nLDI A, K\n")


def test_una_constante_llamada_como_registro_es_una_direccion_directa() -> None:
    # `.equ B, 0x30` wins over the register name inside brackets, the same way
    # it already wins in an immediate operand (no silent indirect mode).
    assert asm(".equ B, 0x30\nLD A, [B]\n") == [0x30, 0x30]


def test_org_no_puede_saltar_el_limite_de_la_pila() -> None:
    with pytest.raises(assembler.AssemblerError, match="stack starts at 0xF0"):
        asm(".org 0xF0\n")


def test_org_no_puede_saltar_el_limite_de_256_bytes() -> None:
    with pytest.raises(assembler.AssemblerError, match="maximum is 256"):
        asm(".org 0xFF\n.db 0x00, 0x00\n")


def test_db_admite_punto_y_coma_dentro_de_una_cadena() -> None:
    assert asm('.db "a; b", 0\n') == [0x61, 0x3B, 0x20, 0x62, 0x00]


def test_una_constante_no_puede_ser_base_indexada() -> None:
    # `[B+3]` is register-indexed syntax; a constant named like a register must
    # not silently select that register (the same rule as plain `[B]`).
    with pytest.raises(assembler.AssemblerError, match="cannot be used as an indexed base"):
        asm(".equ B, 0x30\nLD A, [B+3]\n")
    with pytest.raises(assembler.AssemblerError, match="cannot be used as an indexed base"):
        asm(".equ B, 0x30\nLDW A, [B+3]\n")


def test_org_no_admite_direcciones_negativas() -> None:
    with pytest.raises(assembler.AssemblerError, match="out of range 0..255"):
        asm(".org -1\n")


def test_condicional_if_y_else() -> None:
    assert asm(".equ DEBUG, 0\n.if DEBUG\n.db 1\n.else\n.db 2\n.endif\n") == [2]
    assert asm(".equ DEBUG, 1\n.if DEBUG\n.db 1\n.else\n.db 2\n.endif\n") == [1]
    assert asm(".ifdef DEBUG\n.db 1\n.endif\n") == []
    assert asm(".equ DEBUG, 1\n.ifdef DEBUG\n.db 1\n.endif\n") == [1]
    assert asm(".equ DEBUG, 1\n.ifndef DEBUG\n.db 1\n.else\n.db 2\n.endif\n") == [2]


def test_condicional_if_comparaciones_y_negacion() -> None:
    assert asm(".equ LEVEL, 3\n.if LEVEL == 3\n.db 0xAA\n.endif\n") == [0xAA]
    assert asm(".equ LEVEL, 3\n.if LEVEL != 3\n.db 0xAA\n.endif\n") == []
    assert asm(".equ FLAG, 1\n.if !FLAG\n.db 0xAA\n.endif\n") == []


def test_rept_repite_bloques() -> None:
    assert asm(".rept 3\nNOP\n.endr\n") == [0x20, 0x20, 0x20]
    assert asm(".rept 0\n.db 0xAA\n.endr\n") == []


def test_condicional_sin_endif_es_error() -> None:
    with pytest.raises(assembler.AssemblerError, match="missing .endif"):
        asm(".if 1\nNOP\n")
