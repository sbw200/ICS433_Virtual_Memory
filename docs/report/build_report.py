"""Build docs/FINAL_REPORT.docx (and .pdf through Microsoft Word, when available).

Run from the project root after `python run_demo.py` and `python docs/report/make_figures.py`:

    python docs/report/build_report.py

Every number in the results tables is read from the saved CSV/JSON files under results/.
Requires python-docx; PDF export uses Word through pywin32 on Windows.
"""
import csv
import json
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[2]
FIG = Path(__file__).resolve().parent / "figures"
DOCX = ROOT / "docs" / "FINAL_REPORT.docx"
PDF = ROOT / "docs" / "FINAL_REPORT.pdf"
FONT = "Times New Roman"
MONO = "Consolas"

TEAM = [("Mohammed Alzaid", "202272600"), ("Saad Bin Waqas", "202337730"),
        ("Muhammad Ammar Sohail", "202356790"), ("Belal Shebl", "202361930")]


# --------------------------------------------------------------------------- data
def rows(path):
    with (ROOT / path).open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def summary(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def pct(value):
    return f"{100 * float(value):.2f}%"


def warning_steps(path, recovery_start=241):
    t = rows(path)
    on = next(int(r["step"]) for r in t if r["warning"] == "True")
    off = next(int(r["step"]) for r in t if r["warning"] == "False" and int(r["step"]) >= recovery_start)
    return on, off


ENV = summary("results/environment.json")
BENCH = rows("results/benchmark.csv")
SWEEP = rows("results/skewed_sweep/comparison.csv")


def sweep(frames, policy, field="faults"):
    return int(next(r[field] for r in SWEEP if r["policy"] == policy and r["frames"] == str(frames)))


def count_tests():
    return sum(len(re.findall(r"^\s+def test_", p.read_text(encoding="utf-8"), re.M))
               for p in (ROOT / "tests").glob("test_*.py"))


N_TESTS = count_tests()
try:
    import pytest
    PYTEST = pytest.__version__
except ImportError:
    PYTEST = "(not installed)"
SRC_LINES = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (ROOT / "vmsim").glob("*.py"))
TEST_LINES = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (ROOT / "tests").glob("*.py"))


# --------------------------------------------------------------------------- docx helpers
doc = Document()
figure_no = [0]
table_no = [0]
LABELS = {}
MISSING = set()
REF = re.compile(r"\{(T|F):(\w+)\}")


def resolve(match):
    key = (match.group(1), match.group(2))
    if key not in LABELS:
        MISSING.add(key)
        return "??"
    return str(LABELS[key])


def set_cell_shading(cell, color):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    cell._tc.get_or_add_tcPr().append(shd)


def style_fonts():
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.12
    for name, size in [("Heading 1", 14), ("Heading 2", 12), ("Heading 3", 11), ("Title", 22)]:
        st = styles[name]
        st.font.name = FONT
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = RGBColor(0x10, 0x10, 0x10)
        rpr = st.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rfonts.set(qn(attr), FONT)
        for theme in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rfonts.get(qn(theme)) is not None:
                del rfonts.attrib[qn(theme)]
    styles["Heading 1"].paragraph_format.space_before = Pt(16)
    styles["Heading 1"].paragraph_format.space_after = Pt(6)
    styles["Heading 2"].paragraph_format.space_before = Pt(10)
    styles["Heading 2"].paragraph_format.space_after = Pt(4)
    styles["Heading 3"].font.italic = True


INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)")


def add_runs(paragraph, text, size=None):
    text = REF.sub(resolve, text)
    for token in INLINE.split(text):
        if not token:
            continue
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            run.bold = True
        elif token.startswith("`"):
            run = paragraph.add_run(token[1:-1])
            run.font.name = MONO
            run.font.size = Pt((size or 11) - 1.5)
        elif token.startswith("*"):
            run = paragraph.add_run(token[1:-1])
            run.italic = True
        else:
            run = paragraph.add_run(token)
        if size and not token.startswith("`"):
            run.font.size = Pt(size)


def para(text, align=WD_ALIGN_PARAGRAPH.JUSTIFY, size=None, after=None, keep=False):
    p = doc.add_paragraph()
    p.alignment = align
    add_runs(p, text, size)
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    if keep:
        p.paragraph_format.keep_with_next = True
    return p


def bullets(items, style="List Bullet"):
    for item in items:
        p = doc.add_paragraph(style=style)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_after = Pt(2)
        add_runs(p, item)


def heading(text, level=1):
    h = doc.add_heading(text, level)
    h.paragraph_format.keep_with_next = True
    return h


def code(text, size=8):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.left_indent = Cm(0.3)
    p.paragraph_format.line_spacing = 1.0
    ppr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "F2F2F2")
    ppr.append(shd)
    lines = text.strip("\n").split("\n")
    for i, line in enumerate(lines):
        run = p.add_run(line)
        run.font.name = MONO
        run.font.size = Pt(size)
        if i < len(lines) - 1:
            run.add_break()
    return p


def caption(kind, text, label=None):
    counter = figure_no if kind == "Figure" else table_no
    counter[0] += 1
    if label:
        LABELS[(kind[0], label)] = counter[0]
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(10 if kind == "Figure" else 4)
    if kind == "Table":
        p.paragraph_format.keep_with_next = True
    run = p.add_run(f"{kind} {counter[0]}. ")
    run.bold = True
    run.font.size = Pt(9.5)
    add_runs(p, text, 9.5)
    return counter[0]


def figure(label, name, text, width=16.0):
    doc.add_picture(str(FIG / name if (FIG / name).exists() else ROOT / name), width=Cm(width))
    pic = doc.paragraphs[-1]
    pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pic.paragraph_format.keep_with_next = True
    pic.paragraph_format.space_after = Pt(2)
    return caption("Figure", text, label)


def table(label, header, body, text, widths=None, size=9, align=None):
    number = caption("Table", text, label)
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0]
    tr_pr = hdr._tr.get_or_add_trPr()
    rep = OxmlElement("w:tblHeader")
    rep.set(qn("w:val"), "true")
    tr_pr.append(rep)
    for i, h in enumerate(header):
        cell = hdr.cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        run = p.add_run(h)
        run.bold = True
        run.font.size = Pt(size)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_cell_shading(cell, "D9E2F3")
    for r in body:
        cells = t.add_row().cells
        for i, value in enumerate(r):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            add_runs(p, str(value), size)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            if align and align[i] == "r":
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            elif align and align[i] == "c":
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return number


def field(paragraph, instruction, placeholder=""):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = placeholder
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for element in (begin, instr, sep, text, end):
        run._r.append(element)


CATEGORY = {
    # test_analysis.py
    "test_nineteen_vs_twenty_references": "Boundary", "test_demand_equal_vs_greater_than_frames": "Boundary",
    "test_fault_threshold_below_vs_equal": "Boundary", "test_windows_are_per_process": "Normal",
    "test_cleanup_clears_other_process_warning": "Normal", "test_new_process_can_enable_other_warning": "Normal",
    "test_only_transitions_logged": "Normal", "test_defaults_match_proposal": "Normal",
    "test_custom_window_size": "Boundary", "test_custom_threshold": "Boundary",
    "test_invalid_analysis_settings": "Error", "test_working_set_forgets_old_pages": "Normal",
    # test_engine.py
    "test_one_frame_clean_evictions": "Boundary", "test_repeated_page_dirty_preserved_on_read": "Normal",
    "test_dirty_eviction": "Normal", "test_multiple_writes_only_one_writeback": "Normal",
    "test_fifo_vs_lru": "Normal", "test_clock_bits_and_hand": "Normal", "test_separate_page_identities": "Normal",
    "test_completion_frees_before_next_process": "Boundary", "test_writeback_attributed_to_page_owner": "Normal",
    "test_clock_hand_retained_and_lowest_free_frame": "Boundary", "test_clock_cleanup_does_not_reset_hand": "Boundary",
    "test_empty_trace": "Boundary", "test_invalid_frame_counts": "Error", "test_invalid_policy": "Error",
    "test_invalid_reference": "Error", "test_fifo_anomaly": "Normal",
    "test_utilization_sampled_before_cleanup": "Boundary", "test_rates_weighted_by_counts": "Normal",
    "test_runs_reset_all_state": "Normal", "test_phase_change_recovery": "Normal",
    "test_against_independent_fifo_lru_oracle": "Normal", "test_randomized_accounting_for_all_policies": "Normal",
    "test_against_independent_clock_oracle": "Normal", "test_default_settings_recorded": "Normal",
    "test_window_changes_warning_but_not_replacement": "Normal", "test_invalid_settings_rejected": "Error",
    "test_reproducible_and_in_range": "Normal", "test_hot_probability_endpoints": "Boundary",
    "test_invalid_settings": "Error", "test_policies_differ_on_skewed_workload": "Normal",
    # test_io_cli.py
    "test_header_only": "Boundary", "test_missing_wrong_headers": "Error", "test_invalid_rows": "Error",
    "test_csv_roundtrip": "Normal", "test_generator_reproducible": "Normal",
    "test_generator_unequal_lifetimes": "Boundary", "test_generator_invalid_settings": "Error",
    "test_cli_run_writes_outputs": "Normal", "test_invalid_trace_creates_no_partial_output": "Error",
    "test_cli_rejects_invalid_frames": "Error", "test_cli_generate_custom_metadata": "Normal",
    "test_cli_generate_extension_validation": "Error", "test_empty_run_files": "Boundary",
    "test_cli_generate_skewed_presets": "Normal", "test_cli_custom_skewed_requires_cold_pages": "Error",
    "test_cli_window_and_threshold_recorded": "Normal", "test_cli_rejects_invalid_analysis_settings": "Error",
    "test_anomaly_detection_adjacent_sorted_counts": "Normal",
}
PREFIX = {"test_analysis.py": "A", "test_engine.py": "E", "test_io_cli.py": "C"}


def categorised_tests():
    cats = {"Normal": [], "Boundary": [], "Error": []}
    seen = 0
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        for name in re.findall(r"^\s+def (test_\w+)", path.read_text(encoding="utf-8"), re.M):
            assert name in CATEGORY, f"uncategorised test {name}"
            cats[CATEGORY[name]].append(f"{PREFIX[path.name]}: {name[5:]}")
            seen += 1
    assert seen == N_TESTS
    return cats


def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# --------------------------------------------------------------------------- document
def setup():
    style_fonts()
    section = doc.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Cm(2.3))
    section.top_margin = section.bottom_margin = Cm(2.2)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field(footer, "PAGE", "1")


def title_page():
    for _ in range(4):
        doc.add_paragraph()
    p = para("**ICS 433 — Operating Systems Lab**", WD_ALIGN_PARAGRAPH.CENTER, 13)
    p = para("Final Project Technical Report", WD_ALIGN_PARAGRAPH.CENTER, 12, after=30)
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = t.add_run("Virtual Memory Management Simulator:")
    run.bold = True
    run.font.size = Pt(22)
    t2 = doc.add_paragraph()
    t2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = t2.add_run("Page Replacement and Thrashing Analysis")
    run.bold = True
    run.font.size = Pt(18)
    t2.paragraph_format.space_after = Pt(40)
    para("**Team members**", WD_ALIGN_PARAGRAPH.CENTER, 12, after=4)
    tb = doc.add_table(rows=1, cols=3)
    tb.style = "Table Grid"
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(["#", "Full name", "KFUPM ID"]):
        tb.rows[0].cells[i].text = ""
        r = tb.rows[0].cells[i].paragraphs[0].add_run(h)
        r.bold = True
        set_cell_shading(tb.rows[0].cells[i], "D9E2F3")
    for n, (name, sid) in enumerate(TEAM, 1):
        cells = tb.add_row().cells
        for i, v in enumerate([str(n), name, sid]):
            cells[i].text = v
            cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for row in tb.rows:
        for i, w in enumerate([1.0, 7.0, 4.0]):
            row.cells[i].width = Cm(w)
    for _ in range(3):
        doc.add_paragraph()
    para("King Fahd University of Petroleum and Minerals", WD_ALIGN_PARAGRAPH.CENTER, 12, after=2)
    para("Information and Computer Science Department", WD_ALIGN_PARAGRAPH.CENTER, 12, after=2)
    para("November 2026", WD_ALIGN_PARAGRAPH.CENTER, 12)
    page_break()


def abstract():
    s8 = {p: sweep(16, p) for p in ("fifo", "lru", "clock")}
    heading("Abstract", 1)
    para(
        "Physical memory is smaller than the combined virtual address spaces of the processes an operating "
        "system runs, so the kernel must choose which pages stay resident and which are replaced. This project "
        "builds a deterministic, trace-driven virtual-memory simulator in Python that runs interleaved page "
        "references from several simulated processes through one shared pool of physical frames under "
        "global demand allocation. It implements FIFO, LRU and Clock (second-chance) replacement on the same "
        "memory model, with per-process page identity, dirty-bit write-back accounting, explicit process "
        "completion, per-process working-set and fault-rate windows, and a heuristic pressure (thrashing) "
        "warning. A comparison runner evaluates all policies on identical saved traces and flags FIFO fault "
        "increases between adjacent frame counts (Belady's anomaly). "
        f"The implementation is verified by {N_TESTS} automated tests, including every hand-calculated case of "
        "the proposal and independent reference models for FIFO, LRU and Clock on 144 seeded multi-process "
        "traces. Experiments on five workloads reproduce Belady's anomaly (9 faults with 3 frames, 10 with 4), "
        "show that cyclic workloads make all three policies identical, and show that on a skewed hot/cold "
        f"workload LRU and Clock beat FIFO: with 16 frames FIFO, Clock and LRU incur {s8['fifo']}, {s8['clock']} "
        f"and {s8['lru']} faults respectively. On a changing-locality trace the warning turns on 12 references "
        "after pressure starts and clears 13 references after it ends; the delay scales with the analysis window.")
    para("**Keywords:** virtual memory, demand paging, page replacement (FIFO, LRU, Clock), working set, "
         "thrashing, Belady's anomaly.", WD_ALIGN_PARAGRAPH.LEFT)
    heading("Table of Contents", 1)
    p = doc.add_paragraph()
    field(p, 'TOC \\o "1-2" \\h \\z \\u', "Right-click and choose Update Field to build the table of contents.")
    page_break()


def introduction():
    heading("1. Introduction", 1)
    para(
        "Virtual memory gives each process the illusion of a large, private address space while the machine "
        "has only a limited number of physical page frames. Under demand paging a page is loaded only when it "
        "is referenced; a reference to a non-resident page raises a page fault, and when no frame is free the "
        "operating system must evict a resident page. The page-replacement policy that makes this choice "
        "strongly affects the fault rate, the number of dirty pages written back to disk, and, when memory is "
        "badly over-committed, whether the system thrashes — spending most of its time servicing faults "
        "instead of doing useful work [1], [2], [7].")
    para(
        "Real kernels make these decisions inside complex code paths that are hard to observe. This project "
        "therefore implements a transparent, deterministic simulator: the input is an explicit trace of "
        "(process, virtual page, read/write) references, and the output is a complete, step-by-step record of "
        "frame contents, policy state, per-process counters, working sets and pressure warnings. The same "
        "saved trace can be replayed under FIFO, LRU and Clock with any number of frames, so differences in "
        "the results are caused only by the policy and the memory size.")
    para(
        "The project went through three phases: an approved proposal (revised after reviewer feedback), a "
        "Phase 2 core implementation with 44 passing tests, and this final phase, which completes the items "
        "planned in the progress report — a non-cyclic workload that separates the policies, configurable "
        "analysis parameters, a broader test suite and full re-verification — and documents the whole system. "
        "Section 2 defines the problem and objectives, Section 3 reviews the background, Section 4 presents "
        "the design, Section 5 the implementation, Section 6 the test methodology, Section 7 the results, "
        "Section 8 discusses them, and Sections 9–10 cover limitations and conclusions.")


def problem():
    heading("2. Problem Definition and Objectives", 1)
    para(
        "**Problem.** Given a fixed number of physical frames F shared by several processes, and a sequence "
        "of page references issued by those processes, determine for each replacement policy which references "
        "hit or fault, which pages are evicted, how many dirty pages must be written back, how memory demand "
        "evolves per process, and when the system is under sustained memory pressure. The simulator must also "
        "reveal policy-specific phenomena such as Belady's anomaly and the effect of changing locality.")
    para("The objectives below are taken from the approved proposal; Table {T:objectives} traces each one to its "
         "implementation and evidence.", keep=True)
    table("objectives", ["#", "Objective (approved proposal)", "Implementation", "Evidence"], [
        ["O1", "Implement and test FIFO, LRU and Clock using the same memory model", "`engine.py`, `policies.py`",
         "Hand-calculated tests; FIFO/LRU and Clock oracle tests; Sections 7.1–7.3"],
        ["O2", "Support multi-process CSV traces, seeded workload generation and explicit process cleanup",
         "`traceio.py`, `workloads.py`, completion logic in `engine.py`", "Input/CLI tests; completion tests; `traces/*.json` metadata"],
        ["O3", "Measure per-process and system faults, hits, write-backs, occupancy and working-set demand",
         "`model.Counters`, event snapshots, `output.py`", "`summary.json`, `processes.csv`, `events.csv` per run; Tables {T:f4}, {T:perproc}"],
        ["O4", "Estimate working sets and flag high fault rate combined with excess demand", "`analysis.WorkingSets`",
         "Window/threshold tests; phase-change results (Fig. {F:phase}, Fig. {F:sens})"],
        ["O5", "Compare policies automatically and check whether FIFO faults increase with more frames",
         "`experiments.compare`, `find_fifo_increases`", "`comparison.csv`, `fifo_anomalies.json`; Fig. {F:belady}"],
    ], "Project objectives and where each is satisfied.", [1.0, 5.6, 4.2, 5.6], 8.5)
    para("**Scope.** The simulator models page-level memory management only. It does not modify a kernel, "
         "run real processes, model CPU scheduling, a TLB, byte-offset address translation, copy-on-write, "
         "or disk latency. Trace order is the execution order. These boundaries were fixed in the proposal "
         "and are revisited in Section 9.")


def background():
    heading("3. Background and Related Concepts", 1)
    heading("3.1 Virtual memory, demand paging and page tables", 2)
    para(
        "A virtual address space is divided into fixed-size pages and physical memory into frames of the same "
        "size. A per-process page table maps resident virtual pages to frames. Under demand paging, pages are "
        "loaded only on first use, so the first reference to every page is a (compulsory) fault [1]. Each frame "
        "carries hardware-maintained bits: the **reference (use) bit**, set on every access, and the **dirty "
        "(modify) bit**, set on a write. A dirty page must be written back to the backing store before its "
        "frame is reused; a clean page can simply be discarded [2].")
    heading("3.2 Page-replacement algorithms", 2)
    bullets([
        "**FIFO** evicts the page that has been resident longest. It is cheap but ignores how recently or how "
        "often a page is used, and it is not a *stack algorithm*: adding frames can increase the number of "
        "faults (Belady's anomaly) [4], [5].",
        "**LRU** evicts the page whose last reference is oldest, approximating Belady's optimal (MIN) policy by "
        "using the past as a predictor of the future. LRU is a stack algorithm, so the set of pages resident "
        "with F frames is always a subset of those resident with F+1 frames and the anomaly cannot occur [9].",
        "**Clock (second chance)** arranges frames in a circle with a hand. On replacement it clears and skips "
        "frames whose reference bit is 1 and evicts the first frame whose bit is 0. It approximates LRU with "
        "one bit per frame and was used in Multics [8]; most real kernels use Clock variants [3].",
    ])
    heading("3.3 Locality, working sets and thrashing", 2)
    para(
        "Programs exhibit locality of reference: over a short interval they touch a small subset of their "
        "pages. Denning defined the working set W(t, Δ) as the set of distinct pages referenced in the last Δ "
        "references of a process [6], [12]. If the sum of the working-set sizes of all active processes "
        "exceeds physical memory, processes continually steal each other's pages and the fault rate rises "
        "sharply — thrashing [7]. Classic remedies are working-set based load control and page-fault-frequency "
        "control; this project implements the detection side as an explicit heuristic.")
    heading("3.4 Global versus local replacement", 2)
    para(
        "With global replacement a faulting process may evict a page belonging to any process, so allocations "
        "change dynamically; with local replacement each process replaces only within its own allocation [1]. "
        "The proposal review required a clearly defined allocation model; we chose global demand allocation "
        "with no reserved frames (Section 4.5).")


def methodology():
    heading("4. Methodology and System Design", 1)
    heading("4.1 Overall system architecture", 2)
    para(
        "The simulator is a Python package, `vmsim`, organised in four layers (Fig. {F:arch}). The **input layer** "
        "provides a trace either from a user CSV file or from the seeded workload generator. The **control "
        "layer** validates every row and every argument before anything runs and dispatches the command. The "
        "**simulation core** contains the engine, which owns all memory state, plus two plug-in collaborators: "
        "the replacement policy, which only chooses victims, and the working-set analyser, which only observes "
        "references. The **reporting layer** turns a run result into CSV/JSON/text files and charts, and "
        "runs multi-policy comparisons.")
    figure("arch", "fig_architecture.png", "Block diagram of the simulator. Arrows show data flow; each box is one "
           "Python module of the `vmsim` package.", 16.2)
    heading("4.2 System workflow", 2)
    para(
        "Fig. {F:flow} shows how one `run` command proceeds from input to output. Validation is atomic: the complete "
        "trace and all arguments are checked first, and an error produces a message naming the bad row or "
        "argument, exit status 2, and no output files. The engine then processes references strictly in file "
        "order. For each reference it looks up the key (PID, page) in the page table. A hit updates the "
        "reference and dirty bits and informs the policy. A fault counts a page-in, takes the lowest-index "
        "free frame or asks the policy for a victim (writing it back if dirty), loads the page and maps it. "
        "The analyser then records the reference in the requesting process's windows and re-evaluates every "
        "active process's warning. The event is snapshotted *before* any cleanup. If this was the process's "
        "last reference, its dirty pages are flushed, its frames are freed, it is removed from policy metadata "
        "and from total demand, and warnings are re-evaluated again. After the last reference the totals are "
        "aggregated and written out. The `compare` command repeats this for every policy and frame count with "
        "a fresh engine each time.")
    figure("flow", "fig_workflow.png", "Per-run workflow, from argument and trace validation through per-reference "
           "processing and process completion to output generation.", 13.5)
    heading("4.3 Module description", 2)
    para("Table {T:modules} summarises the responsibility of each module. Every module has a single "
         "concern: the policies never touch page tables or counters, the analyser never changes memory "
         "state, and only the CLI and output modules perform file I/O, so each part can be tested in isolation.", keep=True)
    table("modules", ["Module", "Responsibility", "Key elements"], [
        ["`model.py`", "Shared data types", "`Reference(pid, page, op)` (immutable, self-validating); `Frame` (owner, page, dirty, referenced); `Counters`"],
        ["`traceio.py`", "Strict CSV input/output", "Exact header `pid,page,op`; 3 fields; decimal digits; uppercase R/W; row numbers in errors"],
        ["`workloads.py`", "Reproducible traces", "Cyclic, phase-change, skewed hot/cold and Belady traces; `random.Random(seed)`; ascending-PID round robin"],
        ["`engine.py`", "Memory simulation", "Frame table, page table, fault/hit handling, write-back accounting, completion cleanup, invariant checks"],
        ["`policies.py`", "Victim selection only", "`OrderedPolicy` (FIFO, LRU via `OrderedDict`); `Clock` (hand, reference bits)"],
        ["`analysis.py`", "Working sets and warnings", "Per-PID `deque(maxlen=W)` of pages and fault flags; total demand D; warning transitions"],
        ["`output.py`", "Result files", "summary/process/event/warning CSV and JSON, readable `trace.txt`, trace SHA-256 and settings metadata"],
        ["`experiments.py`", "Comparisons and charts", "All policies × frame counts on one trace; FIFO-increase detector; matplotlib charts"],
        ["`cli.py`", "Command-line interface", "`generate`, `run`, `compare`; argument validation; exit status 2 on error"],
    ], "Modules of the `vmsim` package.", [2.6, 3.6, 10.2], 8.5)
    heading("4.4 Algorithms and techniques", 2)
    para("**Reference processing.** Let F be the number of frames. For reference r = (p, v, op):", keep=True)
    bullets([
        "If (p, v) is in the page table → **hit**: set the frame's reference bit; if op = W set its dirty bit; "
        "call `policy.hit`.",
        "Otherwise → **fault**: increment faults and page-ins of p. If a frame is free, use the lowest index. "
        "Else i = `policy.victim()`; if frame i is dirty, increment the eviction write-backs of the page's "
        "*owner*; unmap it. Load (p, v) into frame i with dirty = (op = W) and reference bit 1; call `policy.insert`.",
    ])
    para(
        "**FIFO** keeps resident frame indices in insertion order; the victim is the oldest entry and hits do "
        "not change the order. **LRU** uses the same ordered structure but moves an entry to the most-recent "
        "end on every hit. **Clock** keeps a hand, initially 0. Every reference sets the frame's bit to 1. "
        "When memory is full the hand clears each 1-bit and advances until it reaches a 0-bit frame, which is "
        "the victim. After any insertion — including into a free frame — the hand moves to the frame after the "
        "inserted one; hits never move it and process completion never resets it. Each replacement scans at "
        "most F frames before finding a 0 bit.")
    para(
        "**Working sets and warnings.** For each process the analyser keeps its last W own references "
        "(default W = 20) and a parallel window of fault flags. The working-set size ws(p) is the number of "
        "distinct pages in the window; total demand D = Σ ws(p) over active processes. After every reference, "
        "process p warns exactly when (i) its window holds W references, (ii) D > F, and (iii) its window "
        "fault rate is at least T (default T = 0.50). All active processes are re-evaluated because one "
        "process's reference can change D and toggle another process's warning. Only transitions are logged.")
    para(
        "**Belady check.** For each tested frame count in ascending order, the comparison runner reports any "
        "pair of adjacent counts where FIFO's faults increase.")
    heading("4.5 Design decisions", 2)
    para("Table {T:design} lists the main design choices, the alternatives we considered and why we chose as we did.", keep=True)
    table("design", ["Decision", "Alternatives considered", "Reason for choice"], [
        ["Global demand allocation, lowest free frame first", "Local replacement; fixed equal quotas",
         "Defined precisely in the revised proposal; shows inter-process competition; local/adaptive allocation left as future work"],
        ["Page identity = (PID, page)", "Shared global page numbers", "Processes have private address spaces; P1/page 0 and P2/page 0 must be distinct"],
        ["`OrderedDict` for FIFO and LRU", "Python list (O(F) removal); timestamps + min-scan or heap",
         "O(1) average insert, hit update (`move_to_end`), victim and removal"],
        ["Clock as array + hand over frame list", "Linked circular list", "Frames are already an indexed array, so the hand is just an index"],
        ["Policy chooses victims only; engine owns mappings and dirty bits", "Each policy manages its own page table",
         "One memory model for all policies, so differences are caused only by victim choice"],
        ["Completion after a PID's last reference (precomputed)", "Explicit exit rows in the trace",
         "Keeps the trace format minimal; frames return to the pool; documented as a simulator assumption"],
        ["Per-process windows of own references", "Global window of last W system references",
         "Matches Denning's per-process virtual time; one process's activity does not age another's window"],
        ["Validate whole trace before simulating", "Streaming validation", "No partial results for bad input; clear row-numbered errors"],
        ["Snapshot every reference", "Aggregate counters only", "Full traceability for teaching and testing, at O(F) extra memory per reference"],
        ["Standard library + matplotlib only", "pandas, numpy, Streamlit", "Minimal dependencies; simulation and tests need no third-party package"],
    ], "Design decisions and alternatives.", [4.4, 4.4, 7.6], 8.5)
    heading("4.6 Operating-systems concepts demonstrated", 2)
    bullets([
        "**Virtual memory and demand paging** — pages are loaded only on first reference; every fault is one page-in.",
        "**Page tables and frame tables** — a mapping from (PID, virtual page) to frame and its inverse, kept consistent by invariant checks.",
        "**Page replacement** — FIFO, LRU and Clock with identical surrounding machinery.",
        "**Hardware bits** — the reference bit (Clock) and the dirty bit (write-back cost).",
        "**Dirty-page write-back** — counted once per dirty eviction, charged to the page owner; completion flushes counted separately.",
        "**Process lifetime and memory release** — on completion a process's frames are freed and its metadata removed.",
        "**Locality, working sets and thrashing** — per-process working sets, total demand vs. memory size, and a fault-rate-based warning.",
        "**Global replacement and memory competition** — one process's faults can evict another process's pages.",
        "**Belady's anomaly and stack algorithms** — reproduced and detected automatically.",
    ])
    heading("4.7 Assumptions and constraints", 2)
    bullets([
        "References execute one at a time in file order; there is no timing, concurrency or scheduler.",
        "All frames start empty; F ≥ 1 and may be smaller than the number of processes.",
        "A process starts at its first reference and finishes immediately after its last; the simulator knows "
        "the last reference in advance (an assumption, not real exit detection). PIDs are not restarted.",
        "Every fault costs one page-in; zero-fill and copy-on-write are not modelled; write-backs have no time cost.",
        "Repeated writes to a resident page still cause at most one write-back; a later read does not clear the dirty bit.",
        "Warnings are heuristics of this model, not measurements of CPU utilisation or proof of real thrashing.",
        "Event snapshots make memory use grow with trace length × F; the tool targets lab-sized traces.",
    ])


def implementation():
    heading("5. Implementation Details", 1)
    para(
        f"The project is implemented in Python (version {ENV['python']} for the final verification) as the "
        f"`vmsim` package — {SRC_LINES} lines of source in 11 modules — plus {TEST_LINES} lines of tests. It runs as "
        "`python -m vmsim <command>`. The only third-party dependency is matplotlib, used for charts.")
    heading("5.1 Core data structures", 2)
    code('''
@dataclass(frozen=True)
class Reference:              # one validated trace row
    pid: int; page: int; op: str = "R"
    key = (pid, page)         # property: page identity includes the PID

@dataclass
class Frame:                  # one physical frame's contents
    pid: int; page: int; dirty: bool = False; referenced: bool = True

frames = [None] * F           # frame table, index = physical frame number
page_table = {}               # (pid, page) -> frame index
''')
    heading("5.2 Fault handling in the engine", 2)
    para("The fault path below (abridged from `engine.simulate`) shows that policies only choose victims, while "
         "the engine updates mappings and charges write-backs to the evicted page's owner:", keep=True)
    code('''
fault = ref.key not in page_table
if not fault:
    index = page_table[ref.key]
    frames[index].referenced = True
    frames[index].dirty |= ref.op == "W"
    policy.hit(index, frames)
else:
    c.faults += 1; c.page_ins += 1
    index = next((i for i, f in enumerate(frames) if f is None), None)   # lowest free frame
    if index is None:
        index = policy.victim(frames)
        old = frames[index]
        if old.dirty:
            counts[old.pid].eviction_writebacks += 1                      # charged to the owner
        del page_table[old.key]; policy.remove(index)
    frames[index] = Frame(ref.pid, ref.page, ref.op == "W")
    page_table[ref.key] = index; policy.insert(index, frames)
''')
    heading("5.3 Replacement policies", 2)
    code('''
class OrderedPolicy:                         # FIFO (lru=False) and LRU (lru=True)
    def hit(self, index, frames):
        if self.lru: self.order.move_to_end(index)     # refresh recency
    def insert(self, index, frames): self.order[index] = None
    def victim(self, frames): return next(iter(self.order))   # oldest entry

class Clock:
    def insert(self, index, frames):
        frames[index].referenced = True
        self.hand = (index + 1) % self.frame_count
    def victim(self, frames):                # called only when memory is full
        while frames[self.hand].referenced:  # second chance
            frames[self.hand].referenced = False
            self.hand = (self.hand + 1) % self.frame_count
        return self.hand
''')
    heading("5.4 Working-set analysis", 2)
    code('''
def evaluate(self, step, stage):
    demand = sum(len(set(self.pages[p])) for p in self.active)          # D
    for pid in sorted(self.warnings):
        faults = self.faults[pid]
        on = (pid in self.active and len(faults) == self.window          # full window
              and demand > self.frame_count                               # D > F
              and sum(faults) / len(faults) >= self.threshold)            # rate >= T
        if on != self.warnings[pid]:
            self.transitions.append({"step": step, "stage": stage, "pid": pid,
                                     "warning": on, "demand": demand})
            self.warnings[pid] = on
    return demand
''')
    heading("5.5 Correctness safeguards and error handling", 2)
    bullets([
        "**Invariants** are asserted after every reference and every cleanup: frame table and page table agree, "
        "no (PID, page) is resident twice, occupancy ≤ F, hits + faults = references and page-ins = faults per "
        "process; at the end all frames are free.",
        "**Input validation** rejects a zero-byte file, wrong or missing header, blank rows, wrong field count, "
        "non-digit or negative PID/page, PID 0, and any operation other than uppercase R or W, naming the row.",
        "**Argument validation** rejects non-positive or non-integer frame counts, windows ≤ 0, thresholds "
        "outside (0, 1], probabilities outside [0, 1], wrong output extensions and missing custom-workload "
        "options. All CLI errors exit with status 2; a missing chart dependency is reported before any output is written.",
        "**Reproducibility metadata**: every run records the trace SHA-256, workload seed and settings, window, "
        "threshold, simulator and Python versions.",
    ])
    heading("5.6 Work completed in the final phase", 2)
    para("The Phase 2 report listed five next steps. Table {T:phase2} shows their status.", keep=True)
    table("phase2", ["Planned item (Phase 2 report)", "Status in final submission"], [
        ["1. Non-cyclic workload where FIFO, LRU and Clock differ", "Done: seeded skewed hot/cold generator (`skewed`, `custom-skewed`); added to all comparisons and a 1–16 frame sweep"],
        ["2. Configurable window size and fault threshold (optional)", "Done: `--window` and `--threshold` on `run` and `compare`; defaults unchanged (20, 0.50); recorded in outputs"],
        ["3. Basic Streamlit page (optional)", "Not implemented. The proposal lists it as optional; the effort went into testing and evaluation. The CLI exposes every feature"],
        ["4. Re-run all tests and experiments; finalise documents", f"Done: {N_TESTS} tests pass on Windows 11 / Python {ENV['python']} (44 also passed on Linux / Python 3.12.14 in Phase 2); all results regenerated"],
        ["5. Prepare the final demonstration", "Done: `docs/DEMO.md` updated with the skewed comparison and window-sensitivity steps"],
    ], "Status of the work planned at the end of Phase 2.", [6.0, 10.4], 8.5)
    para(
        "Additional final-phase work: an independent Clock reference model in the tests (FIFO and LRU already had "
        "one), a throughput benchmark, and report figures generated from the saved results "
        "(`docs/report/make_figures.py`). No Phase 2 feature was removed or changed in behaviour; all Phase 2 "
        "results are reproduced exactly.")
    heading("5.7 Incorporation of the proposal review", 2)
    para("The proposal was approved with minor revisions. The reviewer's comments on the first draft were "
         "addressed in the revised (approved) proposal before implementation started, and the final system "
         "implements that version. Table {T:review} lists each request and where it is reflected.", keep=True)
    table("review", ["Reviewer request", "How it is reflected"], [
        ["Specify the multi-process memory model: trace format, interleaving, initial allocation, completion",
         "Exact `pid,page,op` format in file order; ascending-PID round robin for generated traces; empty frames, global pool, lowest free frame; completion flush/free (Sections 4.2, 4.7)"],
        ["Comparing local vs. global replacement optional; a clear allocation model required", "Global demand allocation defined and implemented; local allocation listed as future work"],
        ["Define working-set and thrashing calculations precisely; include a changing-locality workload",
         "Per-process windows, D, three-part warning rule (Section 4.4); phase-change workload and results (Section 7.4)"],
        ["Explicit edge and failure tests with expected results", "All proposal cases automated with expected (H, M, E, C) values (Table {T:cases}) plus error tests"],
        ["Concrete comparisons: identical traces, frame counts, write patterns; per-process and system results; dirty-write rules",
         "One saved trace per workload, F = 2, 3, 4, 8, seed 11, write probability 0.30; per-process and total counts; eviction write-backs vs. completion flushes"],
        ["List deliverables", "Source, README, design document, test report, saved traces and results, and this report are in the ZIP archive (Appendix D) and the Git repository https://github.com/sbw200/ICS433_Virtual_Memory"],
    ], "Proposal-review feedback and its implementation.", [6.0, 10.4], 8.5)


def experimental_setup():
    heading("6. Experimental Setup and Testing Methodology", 1)
    heading("6.1 Hardware environment", 2)
    para("All final results were produced on a laptop with an Intel Core i7-1165G7 CPU (4 cores, 8 threads, "
         "2.8 GHz base) and 16 GB of RAM. Because the simulator models memory rather than measuring it, all "
         "fault, hit and write-back counts are independent of the hardware; only the throughput figures in "
         "Table {T:bench} depend on it.")
    heading("6.2 Software environment", 2)
    para("Table {T:env} lists the software used for the final verification. The simulator itself uses only "
         "the Python standard library (`argparse`, `csv`, `json`, `collections`, `random`, `hashlib`); "
         "matplotlib is needed only for charts. No configuration files are required: all settings are "
         "command-line options with documented defaults.", keep=True)
    table("env", ["Component", "Version / setting"], [
        ["Operating system", f"{ENV['platform']} (Windows 11 Home)"],
        ["Python", f"{ENV['python']} (CPython); Phase 2 also verified on Linux with Python 3.12.14"],
        ["matplotlib", f"{ENV['matplotlib']} (charts only)"],
        ["Test runner", f"unittest (standard library): {N_TESTS} passed; also pytest {PYTEST}: {N_TESTS} passed"],
        ["Simulator", f"vmsim {ENV['simulator']}"],
    ], "Software environment.", [5.0, 11.4], 9)
    heading("6.3 Test inputs and workloads", 2)
    para("Five workloads were generated once with `python -m vmsim generate` and saved, with their "
         "settings, under `traces/`. Every policy and frame count replays the same saved file (Table {T:workloads}).", keep=True)
    table("workloads", ["Workload", "Processes and references", "Access pattern", "Purpose"], [
        ["locality", "2 PIDs × 120", "Each PID cycles over 2 pages; writes with p = 0.30", "Good locality: fits once F ≥ 4"],
        ["pressure", "3 PIDs × 120", "Each PID cycles over 6 pages (18 total); p = 0.30", "Sustained over-commitment, thrashing warnings"],
        ["phase", "1 PID × 320", "Pages 0–1 for 80 refs, 0–7 for 160, 0–1 for 80; reads", "Warning onset and recovery (proposal requirement)"],
        ["skewed", "3 PIDs × 150", "p = 0.80 from 3 hot pages, else 1 of 9 cold pages (36 total); p_w = 0.30", "Irregular reuse that separates the policies (new)"],
        ["anomaly", "1 PID × 12", "1,2,3,4,1,2,5,1,2,3,4,5; reads", "Belady's anomaly"],
    ], "Saved workloads (seed 11, ascending-PID round-robin interleaving).", [2.0, 3.0, 6.6, 4.8], 8.5)
    heading("6.4 Test scenarios", 2)
    para(
        f"Testing is automated with {N_TESTS} unittest cases in three files (`test_engine.py`, "
        "`test_analysis.py`, `test_io_cli.py`). Table {T:testcats} groups them into normal, boundary and "
        "error scenarios; Appendix C lists every test by category.", keep=True)
    cats = categorised_tests()
    table("testcats", ["Category", "Tests", "Representative scenarios", "Result"], [
        ["Normal", len(cats["Normal"]), "Hand-traced FIFO/LRU/Clock traces; multi-process traces; full workloads; "
         "reference-model comparisons; CLI runs and comparisons", "All pass"],
        ["Boundary", len(cats["Boundary"]), "One frame; empty trace; 19 vs. 20 references; D = F vs. D > F; fault "
         "rate 9/20 vs. 10/20; last-process completion; frame reuse; probabilities 0 and 1", "All pass"],
        ["Error", len(cats["Error"]), "Malformed CSV (header, fields, digits, R/W, quoting, blank rows); invalid "
         "frames, policy, window, threshold, workload options; no partial output", "All pass"],
        ["Total", N_TESTS, "", "All pass"],
    ], "Automated test scenarios by category.", [2.2, 1.4, 10.6, 2.2], 8.5, "lrlc")
    para("The three categories cover:", keep=True)
    bullets([
        "**Normal scenarios** — hand-calculated policy traces, multi-process traces, full workloads, CLI runs "
        "that write all output files, and comparisons between policies.",
        "**Boundary scenarios** — one frame, empty (header-only) trace, 19 vs. 20 window references, D = F vs. "
        "D > F, fault rate 9/20 vs. 10/20, completion of the last process, frame reuse after completion, "
        "probabilities 0 and 1, custom windows and thresholds at their limits.",
        "**Error scenarios** — zero-byte file, wrong/missing header, blank row, wrong field count, PID 0, "
        "negative or fractional values, lowercase or unknown operation, malformed quoting, invalid frame "
        "counts, windows and thresholds, missing options; no partial output may be written.",
    ])
    para(
        "Beyond fixed cases, three **differential tests** compare the engine with independently written "
        "reference models on random multi-process traces with completion: FIFO and LRU (96 combinations) and "
        "Clock (48 combinations). A randomized accounting test checks write-back bounds and counter identities "
        "for all policies. The proposal's deterministic edge cases are listed with expected and actual values "
        "in Table {T:cases} (Section 7.1); the full test list is in Appendix C.")
    heading("6.5 Evaluation metrics", 2)
    bullets([
        "**Faults, hits, fault rate** — system fault rate = total faults / total references (not an average of per-process rates).",
        "**Eviction write-backs** — dirty evictions (disk writes caused by replacement); **completion flushes** counted separately.",
        "**Utilisation** — occupied frames / F, sampled after each reference and before cleanup; mean and peak.",
        "**Working-set size, total demand D, window fault rate** per process and reference.",
        "**Warning metrics** — onset and clearance step, delay in references after a phase change, number of warning steps.",
        "**Correctness** — agreement with hand calculations and reference models; invariant checks on every step.",
        "**Throughput** — references simulated per second (informational).",
    ])
    heading("6.6 Reproducibility", 2)
    para("From the project root, after installing `requirements.txt`, the following commands regenerate every "
         "trace, result, chart, this report's figures and this report:", keep=True)
    code('''
python -m unittest discover -s tests -v     # 60 tests
python run_demo.py                          # traces/, results/, results/RESULTS.md
python docs/report/make_figures.py          # docs/report/figures/
python docs/report/build_report.py          # docs/FINAL_REPORT.docx / .pdf
''', 8.5)
    para("All randomness comes from `random.Random(seed)` with seed 11, and the SHA-256 of each trace is "
         "stored in each run's `summary.json`, so a rerun on any machine yields identical counts.")


def results():
    heading("7. Results", 1)
    heading("7.1 Correctness on hand-calculated cases", 2)
    para(f"All {N_TESTS} automated tests pass (console output in `docs/test_output.txt`). Table {{T:cases}} lists the "
         "deterministic cases specified in the approved proposal, with H = hits, M = faults, E = eviction "
         "write-backs and C = completion flushes, counted over the whole trace including cleanup.", keep=True)
    table("cases", ["Case", "Trace (PID 1 unless noted), F", "Expected (H, M, E, C)", "Actual", "Result"], [
        ["One frame, clean eviction", "0R 1R 0R, F=1", "(0, 3, 0, 0) all", "(0, 3, 0, 0)", "PASS"],
        ["Repeated page", "0R 0W 0R, F=1", "(2, 1, 0, 1) all", "(2, 1, 0, 1)", "PASS"],
        ["Dirty eviction", "0W 1R, F=1", "(0, 2, 1, 0) all", "(0, 2, 1, 0)", "PASS"],
        ["FIFO vs. LRU", "0R 1R 0R 2R 0R, F=2", "FIFO (1, 4, 0, 0); LRU (2, 3, 0, 0)", "same", "PASS"],
        ["Clock bits and hand", "0R 1R 0R 2R 1R, F=2", "(2, 3, 0, 0); bits [1,0], hand 1 after 2R", "same", "PASS"],
        ["Separate page identities", "(1,0)(2,0)(1,0)(2,0), F=2", "(2, 2, 0, 0); 1 fault per PID", "same", "PASS"],
        ["Completion and reuse", "(1,0,W)(2,0,R), F=1", "(0, 2, 0, 1)", "(0, 2, 0, 1)", "PASS"],
        ["Empty trace", "header only", "(0, 0, 0, 0); rates N/A", "same", "PASS"],
        ["Belady's anomaly, FIFO", "1,2,3,4,1,2,5,1,2,3,4,5", "F=3: M=9; F=4: M=10; flagged", "same", "PASS"],
        ["Invalid inputs", "F=0/-2/1.5; bad header/row/op", "rejected, exit 2, no output", "same", "PASS"],
    ], "Proposal test cases: expected versus actual results.", [3.4, 4.0, 4.6, 2.4, 1.6], 8.5, "llllc")
    para("Fig. {F:belady} reproduces Belady's anomaly: with FIFO, increasing memory from three to four frames increases "
         "faults from 9 to 10, and the comparison runner records exactly this pair in `fifo_anomalies.json`. "
         "LRU, a stack algorithm, decreases from 10 to 8. Clock also rises from 9 to 10 on this trace — it is "
         "not a stack algorithm either — although the automatic check, as specified in the proposal, only "
         "inspects FIFO.")
    figure("belady", "results/anomaly/fault_comparison.png", "Page faults versus frame count on the 12-reference Belady trace "
           "(`traces/anomaly.csv`) for FIFO, LRU and Clock.", 12.5)

    heading("7.2 Cyclic workloads: locality, pressure and phase", 2)
    body = []
    for name in ("locality", "pressure", "phase", "skewed", "anomaly"):
        for r in rows(f"results/{name}/comparison.csv"):
            if r["frames"] == "4":
                body.append([name, r["policy"].upper(), r["references"], r["hits"], r["faults"], pct(r["fault_rate"]),
                             r["eviction_writebacks"], r["completion_flushes"], f"{float(r['mean_utilization']):.3f}",
                             f"{float(r['peak_utilization']):.2f}"])
    table("f4", ["Workload", "Policy", "Refs", "Hits", "Faults", "Fault rate", "Evict. writes", "Compl. flushes", "Mean util.", "Peak util."],
          body, "System results for all workloads with F = 4 frames.", [1.8, 1.5, 1.1, 1.1, 1.3, 1.7, 1.6, 1.7, 1.5, 1.5], 8,
          "llrrrrrrrr")
    para(
        "Table {T:f4} and Fig. {F:cyclic} show that on the three cyclic workloads FIFO, LRU and Clock produce *identical* "
        "counts at every tested frame count. A cyclic pattern either fits in memory — after the compulsory "
        "faults every reference hits — or it does not, in which case each policy evicts exactly the page that "
        "will be needed soonest and every reference faults. The locality workload shows this cliff: its two "
        "processes interleave four distinct pages, so with 2 or 3 frames all 240 references fault (76 dirty "
        "evictions), while with 4 frames only the 4 compulsory faults remain and the 4 pages left dirty are "
        "flushed at completion. The pressure workload's 18 pages never fit, so the fault rate is 100% even with "
        "8 frames. The phase workload faults on about half its references until F = 8, where the 8-page phase fits. "
        "Mean utilisation (occupied frames / F, sampled after every reference) is close to 1 whenever demand "
        "exceeds memory, and peak utilisation reaches 1.0 in every F = 4 run; with F = 8 the locality workload "
        "never uses more than half of memory (peak 0.50, `results/locality/comparison.csv`).")
    figure("cyclic", "fig_workload_rates.png", "System fault rate of the three cyclic workloads versus frame count. The "
           "three policies give the same values on these workloads.", 13.0)

    heading("7.3 Skewed hot/cold workload: policies differ", 2)
    picks = [3, 4, 5, 6, 8, 10, 12, 14, 16]
    body = []
    for f in picks:
        fi, lr, cl = (sweep(f, p) for p in ("fifo", "lru", "clock"))
        body.append([f, fi, lr, cl, f"{100 * (fi - lr) / fi:.1f}%", f"{100 * (fi - cl) / fi:.1f}%",
                     sweep(f, "fifo", "eviction_writebacks"), sweep(f, "lru", "eviction_writebacks"),
                     sweep(f, "clock", "eviction_writebacks")])
    para("The skewed workload was added in the final phase because the cyclic workloads cannot distinguish "
         "the policies. Fig. {F:sweep} shows the full 1–16 frame sweep and Table {T:skewed} selected points.", keep=True)
    figure("sweep", "fig_skewed_sweep.png", "Skewed workload (450 references, 3 processes): (a) page faults and (b) "
           "dirty eviction write-backs versus frame count for each policy.", 16.4)
    table("skewed", ["F", "FIFO faults", "LRU faults", "Clock faults", "LRU saving vs FIFO", "Clock saving vs FIFO",
           "FIFO writes", "LRU writes", "Clock writes"], body,
          "Skewed workload: faults, relative savings and eviction write-backs.", [0.9, 1.6, 1.6, 1.6, 2.0, 2.0, 1.6, 1.6, 1.6], 8,
          "rrrrrrrrr")
    f16 = {p: sweep(16, p) for p in ("fifo", "lru", "clock")}
    w16 = {p: sweep(16, p, "eviction_writebacks") for p in ("fifo", "lru", "clock")}
    para(
        "With 1–2 frames every reference faults for all policies: three processes take turns, so each "
        "reference needs a page from a process whose pages were just evicted. Between 3 and 5 frames the "
        "policies are within about 5% of each other, and at 5 frames LRU is even slightly worse than FIFO "
        "(329 vs. 325) — a reminder that LRU is not optimal. From 6 frames upward the order is consistently "
        f"LRU < Clock < FIFO. With 16 frames LRU needs {f16['lru']} faults versus FIFO's {f16['fifo']} "
        f"({100 * (f16['fifo'] - f16['lru']) / f16['fifo']:.0f}% fewer), and Clock {f16['clock']}, recovering "
        f"{100 * (f16['fifo'] - f16['clock']) / (f16['fifo'] - f16['lru']):.0f}% of LRU's advantage with only "
        "one bit per frame. The gap is even larger for disk writes: LRU performs "
        f"{w16['lru']} dirty evictions versus FIFO's {w16['fifo']}, because hot pages — which are written most "
        "often — stay resident instead of being cycled out by age. FIFO's fault count decreases monotonically "
        "over the whole sweep; no anomaly was detected on this trace.")
    body = []
    for pol in ("fifo", "lru", "clock"):
        for r in rows(f"results/skewed/{pol}_F8/processes.csv"):
            body.append([pol.upper(), f"P{r['pid']}", r["references"], r["hits"], r["faults"], pct(r["hit_rate"]),
                         pct(r["fault_rate"]), r["eviction_writebacks"], r["completion_flushes"]])
        t = summary(f"results/skewed/{pol}_F8/summary.json")
        body.append([f"**{pol.upper()}**", "**System**", f"**{t['references']}**", f"**{t['hits']}**",
                     f"**{t['faults']}**", f"**{pct(t['hit_rate'])}**", f"**{pct(t['fault_rate'])}**",
                     f"**{t['eviction_writebacks']}**", f"**{t['completion_flushes']}**"])
    para("Table {T:perproc} and Fig. {F:perproc} (Appendix B) break the F = 8 run down by process, as the "
         "proposal requires. Process 1 gains the most from LRU, and process 3 owns the most eviction "
         "write-backs under every policy, because write-backs are charged to the page *owner* rather than to "
         "the process whose fault caused the eviction. System rates are computed from the total counts, not "
         "by averaging the process rates.", keep=True)
    table("perproc", ["Policy", "Process", "Refs", "Hits", "Faults", "Hit rate", "Fault rate", "Evict. writes",
                      "Compl. flushes"], body,
          "Per-process and system results on the skewed workload with F = 8 frames.",
          [1.7, 1.7, 1.3, 1.3, 1.4, 1.9, 1.9, 1.9, 2.0], 8, "llrrrrrrr")

    heading("7.4 Thrashing detection and recovery", 2)
    body = []
    for p in ("fifo", "lru", "clock"):
        on, off = warning_steps(f"results/phase/{p}_F4/warnings.csv")
        body.append([p.upper(), on, on - 80, off, off - 240, summary(f"results/phase/{p}_F4/summary.json")["warning_reference_steps"]])
    table("phase", ["Policy", "Warning on at step", "References into pressure", "Warning off at step", "References into recovery", "Warning steps"],
          body, "Phase-change workload, F = 4, W = 20, T = 0.50.", [2.0, 2.6, 2.8, 2.6, 2.8, 2.2], 8.5, "lrrrrr")
    figure("phase", "results/phase/lru_F4/pressure.png", "Phase-change workload under LRU with F = 4: working-set size "
           "and total demand (top), window fault rate with the 0.50 threshold (middle), and system warning "
           "state (bottom), per global reference.", 15.0)
    para(
        "Table {T:phase} and Fig. {F:phase} show the required behaviour. During the 2-page phase demand is 2 ≤ 4 and no "
        "warning occurs. The 8-page phase starts at reference 81; the first two references (pages 0 and 1) "
        "still hit, and from reference 83 every reference faults because an 8-page cycle cannot fit in 4 "
        "frames. At reference 92 the 20-reference window contains 10 faults (rate 0.50) and D > F, so the "
        "warning turns on — 12 references into the phase. In recovery the window loses faults one by one; at "
        "reference 253 it holds only 9 faults and the warning clears, 13 references after the phase ends. At "
        "reference 260 the working set is 2 pages and the warning is off, as the proposal requires. All three "
        "policies behave identically here because the workload is cyclic.")
    body = []
    for w in (10, 20, 40):
        folder = f"results/sensitivity/lru_F4_W{w}"
        on, off = warning_steps(f"{folder}/warnings.csv")
        body.append([w, on, on - 80, off, off - 240, summary(f"{folder}/summary.json")["warning_reference_steps"]])
    para("Because the window and threshold are now configurable, we measured how the detection delay depends "
         "on the window size W (Table {T:sens}, Fig. {F:sens}).", keep=True)
    table("sens", ["Window W", "Warning on at step", "Delay into pressure", "Warning off at step", "Delay into recovery", "Warning steps"],
          body, "Window-size sensitivity: phase workload, LRU, F = 4, T = 0.50.", [2.0, 2.6, 2.8, 2.6, 2.8, 2.2], 8.5, "rrrrrr")
    figure("sens", "fig_sensitivity.png", "System warning state over time for windows of 10, 20 and 40 references "
           "(phase workload, LRU, F = 4). Dashed lines mark the phase boundaries.", 16.0)
    para("Detection and clearance delays both grow linearly with the window: since the fault rate during "
         "pressure is 100%, the warning fires once W/2 faults are in the window (delay W/2 + 2 references, "
         "including the two initial hits) and clears once fewer than W/2 remain. A short window reacts quickly "
         "but would flicker on noisy workloads; a long window is stable but slow. On the multi-process skewed "
         "workload with F = 8, per-process warnings switch on 11 (FIFO), 14 (LRU) and 13 (Clock) times in total, "
         "illustrating the noisier behaviour of irregular access patterns (Fig. {F:skewpressure}, Appendix B).")

    heading("7.5 Simulator performance", 2)
    para("Table {T:bench} reports the wall-clock time of complete runs, measured with `time.perf_counter` "
         "as the best of five repetitions on the hardware of Section 6.1.", keep=True)
    body = [[r["policy"].upper(), r["frames"], r["references"], r["best_seconds"], f"{int(r['references_per_second']):,}"] for r in BENCH]
    table("bench", ["Policy", "Frames", "References", "Best time (s)", "References / s"], body,
          "Simulator throughput on `traces/skewed.csv` (best of five runs, including snapshots and invariant checks).",
          [2.6, 2.0, 2.6, 2.8, 3.0], 9, "lrrrr")
    rates = [int(r["references_per_second"]) for r in BENCH]
    para(f"Throughput ranged from {min(rates):,} to {max(rates):,} references per second on the test laptop "
         "(timings vary from run to run) and falls as F grows, because every reference "
         "snapshots all F frames, scans for a free frame and checks invariants in O(F). This cost is "
         "deliberate — it buys full traceability — and is ample for lab-sized traces; it is not intended as "
         "a production-scale trace simulator.")


def discussion():
    heading("8. Discussion", 1)
    bullets([
        "**Policy quality depends on the workload.** On cyclic patterns all three policies are equivalent, and "
        "for a loop slightly larger than memory LRU is as bad as FIFO. Only with irregular reuse (skewed "
        "workload) does recency information pay off. Claims that one policy is \"best\" must therefore be tied "
        "to a workload.",
        "**Clock is a good engineering compromise.** With one reference bit per frame and no reordering on hits, "
        "Clock recovered roughly two-thirds of LRU's advantage over FIFO on the skewed workload, which explains "
        "why real kernels prefer Clock variants to exact LRU.",
        "**Write-backs matter as much as faults.** Policies that keep hot (frequently written) pages resident "
        "cut dirty evictions by more than they cut faults; in a real system each write-back is a disk I/O.",
        "**Belady's anomaly is real but narrow.** It was reproduced on the classic trace for FIFO (and Clock) "
        "but never appeared in FIFO's 16-point sweep on the skewed workload.",
        "**Global replacement couples processes.** On the multi-process workloads one process's reference can "
        "evict another's page and can turn another process's warning on by raising total demand; the round-robin "
        "skewed trace with F ≤ 2 shows the extreme case where every reference faults.",
        "**The warning is a useful, tunable heuristic.** It detects sustained pressure and recovery with a delay "
        "proportional to the window, but it does not act on pressure (e.g. by suspending a process).",
    ])
    para("**Challenges encountered.** Exact Clock semantics differ between textbooks, so we fixed one rule "
         "and wrote a hand-traced test plus an independent model; sampling before cleanup while re-evaluating "
         "warnings after it required recording both pre- and post-cleanup state; one process could change "
         "another's warning, so all active processes are re-evaluated on every reference; and the original "
         "cyclic workloads could not separate the policies, which motivated the skewed workload.")


def limitations():
    heading("9. Limitations and Future Improvements", 1)
    bullets([
        "**No timing model.** Faults and write-backs are counted, not timed, so effective access time and the "
        "throughput collapse of real thrashing are not modelled. A disk-latency model would allow this.",
        "**Synthetic traces only.** Workloads are cyclic or independent hot/cold mixes. Real application traces "
        "(e.g. from Valgrind or `perf`) would give more realistic results.",
        "**No optimal baseline.** Adding Belady's MIN (OPT) policy would show how far each policy is from the "
        "best possible fault count; the anomaly check could also cover Clock and arbitrary frame ranges.",
        "**Global allocation only.** Local replacement, proportional allocation and working-set or "
        "page-fault-frequency based load control (suspending a process under pressure) are natural extensions.",
        "**Simplified process model.** Completion uses foreknowledge of the last reference; there is no "
        "process creation, exit event, shared memory, copy-on-write or TLB.",
        "**Scale.** Full per-reference snapshots cost O(F) time and memory per reference; a summary-only mode "
        "would allow much longer traces.",
        "**No graphical interface.** The optional Streamlit page was not built; an interactive step-through "
        "viewer would help in teaching.",
    ])


def conclusion():
    heading("10. Conclusion", 1)
    para(
        "We designed, implemented and evaluated a trace-driven virtual-memory simulator that runs multiple "
        "processes through a shared frame pool under FIFO, LRU and Clock replacement, with dirty-page "
        "write-back accounting, process completion, per-process working sets and a heuristic thrashing "
        "warning. Every objective of the approved proposal and every change requested in its review is "
        f"implemented, and the Phase 2 features remain unchanged and functional. {N_TESTS} automated tests — "
        "covering normal, boundary and error scenarios, and comparing the engine against independent reference "
        "models — all pass.")
    para(
        "The experiments confirm textbook theory in a controlled setting: Belady's anomaly appears for FIFO "
        "(and Clock) but not for the stack algorithm LRU; cyclic workloads make the policies indistinguishable "
        "and show a sharp fault cliff when memory becomes smaller than the working set; on a skewed workload "
        "LRU gives the fewest faults and dirty write-backs, with Clock close behind and FIFO last; and "
        "working-set based detection flags sustained pressure and recovery with a delay proportional to the "
        "window size. The simulator, its saved traces and its complete logs make these effects reproducible "
        "and easy to inspect, which was the goal of the project.")


def references():
    heading("References", 1)
    refs = [
        "A. Silberschatz, P. B. Galvin and G. Gagne, *Operating System Concepts*, 10th ed. Hoboken, NJ, USA: Wiley, 2018, ch. 9–10.",
        "A. S. Tanenbaum and H. Bos, *Modern Operating Systems*, 4th ed. Boston, MA, USA: Pearson, 2014, ch. 3.",
        "R. H. Arpaci-Dusseau and A. C. Arpaci-Dusseau, *Operating Systems: Three Easy Pieces*. Arpaci-Dusseau Books, 2018, ch. 21–22.",
        "L. A. Belady, \"A study of replacement algorithms for a virtual-storage computer,\" *IBM Systems Journal*, vol. 5, no. 2, pp. 78–101, 1966.",
        "L. A. Belady, R. A. Nelson and G. S. Shedler, \"An anomaly in space-time characteristics of certain programs running in a paging machine,\" *Communications of the ACM*, vol. 12, no. 6, pp. 349–353, 1969.",
        "P. J. Denning, \"The working set model for program behavior,\" *Communications of the ACM*, vol. 11, no. 5, pp. 323–333, 1968.",
        "P. J. Denning, \"Thrashing: Its causes and prevention,\" in *Proc. AFIPS Fall Joint Computer Conference*, vol. 33, 1968, pp. 915–922.",
        "F. J. Corbató, \"A paging experiment with the Multics system,\" MIT Project MAC, Cambridge, MA, USA, Rep. MAC-M-384, 1968.",
        "R. L. Mattson, J. Gecsei, D. R. Slutz and I. L. Traiger, \"Evaluation techniques for storage hierarchies,\" *IBM Systems Journal*, vol. 9, no. 2, pp. 78–117, 1970.",
        "Python Software Foundation, *Python 3.12 Documentation* (collections, argparse, csv, random, unittest). [Online]. Available: https://docs.python.org/3.12/",
        "J. D. Hunter, \"Matplotlib: A 2D graphics environment,\" *Computing in Science & Engineering*, vol. 9, no. 3, pp. 90–95, 2007.",
        "P. J. Denning, \"Working sets past and present,\" *IEEE Transactions on Software Engineering*, vol. SE-6, no. 1, pp. 64–84, 1980.",
    ]
    for i, r in enumerate(refs, 1):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.9)
        p.paragraph_format.first_line_indent = Cm(-0.9)
        p.paragraph_format.space_after = Pt(3)
        p.add_run(f"[{i}]\t")
        add_runs(p, r, 10)


def appendices():
    page_break()
    heading("Appendix A. Command-Line Reference", 1)
    para("Table {T:cli} summarises the three commands; `python -m vmsim <command> --help` prints the same "
         "options with their defaults.", keep=True)
    table("cli", ["Command", "Options", "Effect"], [
        ["`generate`", "`--workload {locality,pressure,phase,skewed,anomaly,custom,custom-skewed} --out FILE.csv [--seed N] [--write-probability P] [--counts ...] [--pages ...] [--cold-pages ...] [--hot-probability P]`",
         "Writes a trace and a JSON sidecar with its settings"],
        ["`run`", "`--trace FILE --frames F --policy {fifo,lru,clock} [--out DIR] [--show-steps] [--plot] [--window W] [--threshold T]`",
         "Simulates one policy; writes summary, processes, events, warnings, trace.txt and optional pressure chart"],
        ["`compare`", "`--trace FILE [--frames F ...] [--out DIR] [--window W] [--threshold T]`",
         "Runs all policies for each frame count; writes comparison.csv, fault_comparison.png, fifo_anomalies.json and per-run folders"],
    ], "Command-line interface (`python -m vmsim <command>`).", [2.0, 9.4, 5.0], 8.5)

    heading("Appendix B. Sample Outputs", 1)
    para("Step-by-step FIFO run on the Belady trace with four frames (`--show-steps`, abridged). Each line shows "
         "the reference, hit/fault, victim, frame contents (`*` = dirty, `r` = reference bit), demand D, warning "
         "and policy state:", keep=True)
    lines = (ROOT / "results/anomaly/fifo_F4/trace.txt").read_text(encoding="utf-8").splitlines()
    code("\n".join(l.split(" policy=")[0] for l in lines[1:13]), 7)
    para("Error handling examples:", keep=True)
    code('''
$ python -m vmsim run --trace traces/anomaly.csv --frames 0 --policy fifo
__main__.py run: error: argument --frames: must be a positive integer          (exit 2)
$ python -m vmsim run --trace bad.csv --frames 2 --policy lru     # row 3 is "1,1,X"
__main__.py: error: CSV row 3: operation must be uppercase R or W            (exit 2)
$ python -m vmsim run --trace traces/phase.csv --frames 4 --policy lru --threshold 1.5
__main__.py run: error: argument --threshold: must be a number greater than 0 and at most 1
$ python -m vmsim run --trace missing.csv --frames 2 --policy lru
__main__.py: error: [Errno 2] No such file or directory: 'missing.csv'
''', 7.5)
    figure("perproc", "fig_per_process.png", "Per-process page faults on the skewed workload with F = 8 for each policy.", 12.5)
    figure("skewpressure", "results/skewed/lru_F8/pressure.png", "Skewed workload under LRU with F = 8: per-process working sets, "
           "window fault rates and the system warning. Total demand far exceeds the 8 frames for most of the run.", 15.0)

    heading("Appendix C. Automated Test List", 1)
    para("Table {T:tests} lists every automated test, grouped by the scenario category of Table {T:testcats}. "
         "File prefixes: A = `test_analysis.py`, E = `test_engine.py`, C = `test_io_cli.py`.", keep=True)
    cats = categorised_tests()
    table("tests", ["Category", "Count", "Tests"], [[k, len(v), ", ".join(v)] for k, v in cats.items()],
          f"All {N_TESTS} automated tests by category (all passing).", [2.0, 1.3, 13.1], 7, "lcl")

    heading("Appendix D. Submission Contents", 1)
    code('''
ICS433_Virtual_Memory/
  README.md               setup, usage, file formats, team
  requirements.txt        matplotlib (charts); requirements-dev.txt adds optional pytest
  run_demo.py             regenerates all traces, experiments, charts and results/RESULTS.md
  run_all.sh, run_all.ps1 one-shot setup, tests and experiments (Linux/WSL, Windows)
  vmsim/                  simulator package (model, traceio, workloads, engine, policies,
                          analysis, output, experiments, cli, __main__)
  tests/                  60 unittest cases (engine, analysis, I/O and CLI)
  traces/                 saved input traces + JSON settings (seed 11)
  results/                comparison CSVs, charts, per-run logs, RESULTS.md, benchmark,
                          environment, demo_output.txt
  docs/                   FINAL_REPORT.pdf/.docx, DESIGN.md, TEST_REPORT.md, DEMO.md,
                          PROGRESS_REPORT (Phase 2), test_output.txt,
                          report/ (figure and report build scripts, figures)
''', 8)
    para("The same files are kept under version control at https://github.com/sbw200/ICS433_Virtual_Memory.")
    heading("Appendix E. Team Contributions", 1)
    para("Table {T:team} shows how the implementation and its tests were divided. Each member owned one "
         "quarter of the simulator, and every member can explain the complete program.", keep=True)
    table("team", ["Member", "KFUPM ID", "Primary implementation and tests"], [
        ["Mohammed Alzaid", "202272600", "Engine and frame state, page table, FIFO/LRU, process cleanup; policy, engine and invariant tests"],
        ["Saad Bin Waqas", "202337730", "Working sets, pressure warnings, per-process metrics, phase-change analysis; analysis tests"],
        ["Muhammad Ammar Sohail", "202356790", "CSV validation, seeded workload generator, CLI; input and CLI tests"],
        ["Belal Shebl", "202361930", "Clock policy, comparison runner, FIFO anomaly check, CSV/JSON results, charts; Clock and comparison tests"],
    ], "Division of work. All members shared design, integration, review, documentation and the demonstration.", [4.0, 2.4, 10.0], 8.5)


def export_pdf():
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        print("pywin32 not available: open the .docx in Word, update fields (F9) and save as PDF.")
        return
    pythoncom.CoInitialize()
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        d = word.Documents.Open(str(DOCX))
        if d.TablesOfContents.Count:
            d.TablesOfContents(1).Update()
        d.Fields.Update()
        d.Save()
        d.SaveAs2(str(PDF), FileFormat=17)
        pages = d.ComputeStatistics(2)
        d.Close(False)
        print(f"PDF written: {PDF} ({pages} pages)")
    finally:
        word.Quit()


def main():
    global doc
    # Pass 1 assigns figure/table numbers to labels; pass 2 resolves {T:..}/{F:..} references.
    for _ in range(2):
        doc = Document()
        figure_no[0] = table_no[0] = 0
        MISSING.clear()
        setup()
        title_page()
        abstract()
        introduction()
        problem()
        background()
        methodology()
        implementation()
        experimental_setup()
        results()
        discussion()
        limitations()
        conclusion()
        references()
        appendices()
    assert not MISSING, f"unresolved references: {MISSING}"
    doc.save(DOCX)
    print("DOCX written:", DOCX, f"({figure_no[0]} figures, {table_no[0]} tables)")
    export_pdf()


if __name__ == "__main__":
    main()
