"""Build docs/FINAL_REPORT.docx (and .pdf through Microsoft Word, when available).

Run from the project root after run_demo.sh / run_demo.ps1 and `python docs/report/make_figures.py`:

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


ENV = (ROOT / "results/environment.txt").read_text(encoding="utf-8-sig").splitlines()
GCC, OS_NAME = ENV[0].strip(), ENV[1].strip()
BENCH = rows("results/benchmark.csv")
SWEEP = rows("results/skewed_sweep/comparison.csv")


def sweep(frames, policy, field="faults"):
    return int(next(r[field] for r in SWEEP if r["policy"] == policy and r["frames"] == str(frames)))


TEST_FILE = ROOT / "tests" / "test_vmsim.c"
TEST_ROWS = re.findall(r"\{'([AEC])', \"(\w+)\", (NORMAL|BOUNDARY|ERROR),", TEST_FILE.read_text(encoding="utf-8"))
N_TESTS = len(TEST_ROWS)
SRC_FILES = sorted((ROOT / "src").glob("*.[ch]"))
SRC_LINES = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in SRC_FILES)
TEST_LINES = len(TEST_FILE.read_text(encoding="utf-8").splitlines())
import platform
import matplotlib
PYTHON_VERSION = platform.python_version()
MPL_VERSION = matplotlib.__version__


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


def categorised_tests():
    cats = {"Normal": [], "Boundary": [], "Error": []}
    for group, name, category in TEST_ROWS:
        cats[category.capitalize()].append(f"{group}: {name}")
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
    p = para("**ICS 433: Operating Systems Lab**", WD_ALIGN_PARAGRAPH.CENTER, 13)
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
        "builds a deterministic, trace-driven virtual-memory simulator in C that runs interleaved page "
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
        "badly over-committed, whether the system thrashes, spending most of its time servicing faults "
        "instead of doing useful work [1], [2], [7].")
    para(
        "Real kernels make these decisions inside complex code paths that are hard to observe. This project "
        "therefore implements a transparent, deterministic simulator: the input is an explicit trace of "
        "(process, virtual page, read/write) references, and the output is a complete, step-by-step record of "
        "frame contents, policy state, per-process counters, working sets and pressure warnings. The same "
        "saved trace can be replayed under FIFO, LRU and Clock with any number of frames, so differences in "
        "the results are caused only by the policy and the memory size.")
    para(
        "The rest of the report is organised as follows. Section 2 defines the problem and objectives, "
        "Section 3 reviews the background, Section 4 presents the design, Section 5 the implementation, "
        "Section 6 the test methodology, Section 7 the results, Section 8 discusses them, and Sections 9 "
        "and 10 cover limitations and conclusions.")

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
        ["O1", "Implement and test FIFO, LRU and Clock using the same memory model", "`engine.c`, `policy.c`",
         "Hand-calculated tests; FIFO/LRU and Clock oracle tests; Sections 7.1 to 7.3"],
        ["O2", "Support multi-process CSV traces, seeded workload generation and explicit process cleanup",
         "`trace.c`, `workload.c`, completion logic in `engine.c`", "Input/CLI tests; completion tests; `traces/*.json` metadata"],
        ["O3", "Measure per-process and system faults, hits, write-backs, occupancy and working-set demand",
         "`Counters`, event snapshots, `output.c`", "`summary.json`, `processes.csv`, `events.csv` per run; Tables {T:f4}, {T:perproc}"],
        ["O4", "Estimate working sets and flag high fault rate combined with excess demand", "`analysis.c` (`WorkingSets`)",
         "Window/threshold tests; phase-change results (Fig. {F:phase}, Fig. {F:sens})"],
        ["O5", "Compare policies automatically and check whether FIFO faults increase with more frames",
         "`compare` command in `cli.c`", "`comparison.csv`, `fifo_anomalies.json`; Fig. {F:belady}"],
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
        "Programs tend to reuse a small group of pages for a while before moving on to others. This is "
        "called locality. The working set of a process is the set of different pages it used in its last "
        "few references [6], [12]. If the working sets of all running processes together need more frames "
        "than memory has, the processes keep taking frames from each other and almost every reference "
        "becomes a fault. This is called thrashing [7]. This project detects that situation with a simple "
        "warning rule (Section 4.4).")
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
        "The simulator is a C program, `vmsim`, organised in four layers (Fig. {F:arch}). The **input layer** "
        "provides a trace either from a user CSV file or from the seeded workload generator. The **control "
        "layer** validates every row and every argument before anything runs and dispatches the command. The "
        "**simulation core** contains the engine, which owns all memory state, plus two plug-in collaborators: "
        "the replacement policy, which only chooses victims, and the working-set analyser, which only observes "
        "references. The **reporting layer** turns a run result into CSV/JSON/text files and runs multi-policy "
        "comparisons; a short Python script draws the charts from those files.")
    figure("arch", "fig_architecture.png", "Block diagram of the simulator. Arrows show data flow; each box is one "
           "C source file (charts are drawn by `visualize.py`).", 16.2)
    heading("4.2 System workflow", 2)
    para(
        "Fig. {F:flow} shows how one `run` command proceeds from input to output. Validation is atomic: the complete "
        "trace and all arguments are checked first, and an error produces a message naming the bad row or "
        "argument, exit status 2, and no output files. The engine then processes references strictly in file "
        "order. For each reference it searches the frame table for (PID, page). A hit updates the "
        "reference and dirty bits and informs the policy. A fault counts a page-in, takes the lowest-index "
        "free frame or asks the policy for a victim (writing it back if dirty) and loads the page. "
        "The analyser then records the reference in the requesting process's windows and re-evaluates every "
        "active process's warning. The event is snapshotted *before* any cleanup. If this was the process's "
        "last reference, its dirty pages are flushed, its frames are freed, it is removed "
        "from total demand, and warnings are re-evaluated again. After the last reference the totals are "
        "aggregated and written out. The `compare` command repeats this for every policy and frame count with "
        "a fresh engine each time.")
    figure("flow", "fig_workflow.png", "Per-run workflow, from argument and trace validation through per-reference "
           "processing and process completion to output generation.", 13.5)
    heading("4.3 Module description", 2)
    para("Table {T:modules} summarises the responsibility of each source file. Every file has a single "
         "concern: the policies only pick victims, the analyser never changes memory "
         "state, and only the CLI and output modules perform file I/O, so each part can be tested in isolation.", keep=True)
    table("modules", ["File", "Responsibility", "Key elements"], [
        ["`vmsim.h`", "Shared types and declarations", "`Ref {pid, page, op}`; `Frame` (used, owner, page, dirty, referenced, stamp); `Memory`; `Counters`; `Event`; `RunResult`"],
        ["`trace.c`", "Strict CSV input/output", "Exact header `pid,page,op`; 3 fields; decimal digits; uppercase R/W; row numbers in errors"],
        ["`workload.c`, `rng.c`", "Reproducible traces", "Cyclic, phase-change, skewed hot/cold and Belady traces; Mersenne Twister seeded generator; ascending-PID round robin"],
        ["`engine.c`", "Memory simulation", "Frame table search, fault/hit handling, write-back accounting, completion cleanup, `assert` checks"],
        ["`policy.c`", "Victim selection only", "FIFO and LRU: smallest stamp; Clock: hand and reference bits"],
        ["`analysis.c`", "Working sets and warnings", "Per-PID circular buffers of the last W pages and fault flags; total demand D; warning transitions"],
        ["`output.c`", "Result files", "summary/process/event/pressure/warning CSV and JSON, readable `trace.txt`"],
        ["`cli.c`, `main.c`", "Command-line interface", "`generate`, `run`, `compare`, `bench`; option checking; exit status 2 on error"],
        ["`util.c`", "Helpers", "Error messages; memory allocation that stops cleanly if memory runs out"],
        ["`visualize.py`", "Charts (Python)", "Reads the CSV output and draws `fault_comparison.png` and `pressure.png`; writes `results/RESULTS.md`"],
    ], "Source files of the simulator.", [2.8, 3.6, 10.0], 8.5)
    heading("4.4 Algorithms and techniques", 2)
    para("**Reference processing.** Each line of the trace says which process (PID) uses which page, and "
         "whether it reads (R) or writes (W). For each reference:", keep=True)
    bullets([
        "**Hit** (the page is already in memory): set the frame's reference bit, set its dirty bit if the "
        "reference is a write, and tell the policy so it can update its order.",
        "**Fault** (the page is not in memory): count a fault. If there is an empty frame, use the first one. "
        "Otherwise ask the policy for a victim frame. If the victim page is dirty, count one write-back for "
        "the process that owns that page. Then load the new page into the frame.",
    ])
    para(
        "**FIFO** gives a frame a stamp (an increasing counter) when a page is loaded into it and replaces the "
        "frame with the smallest (oldest) stamp. **LRU** also renews the stamp every time the page is used, so "
        "the victim is the page that has not been used for the longest time. **Clock** gives every frame a reference bit that "
        "is set to 1 when the page is used. A hand moves around the frames: a frame with bit 1 gets a second "
        "chance (its bit is set to 0 and the hand moves on), and the first frame with bit 0 is replaced. "
        "After a page is loaded the hand points to the next frame.")
    para(
        "**Working sets and warnings.** For each process the simulator remembers its last W pages (default "
        "W = 20) and whether each of those references was a fault. The working-set size of a process is the "
        "number of different pages in that list. Adding the working-set sizes of all running processes gives "
        "the total demand D. A process gets a warning when all three of these are true: (1) it has made at "
        "least W references, (2) D is larger than the number of frames F, and (3) at least T of its last W "
        "references were faults (default T = 0.50, i.e. half). The check is repeated for every process "
        "after each reference, because one process's references change D for everyone.")
    para(
        "**Belady check.** The comparison tool runs FIFO with each frame count in increasing order and "
        "reports any case where more frames gave more faults.")
    heading("4.5 Design decisions", 2)
    para("Table {T:design} lists the main choices we made, the other options we considered, and why we picked ours.", keep=True)
    table("design", ["Decision", "Alternatives considered", "Reason for choice"], [
        ["All processes share one pool of frames (global replacement)", "Each process gets a fixed number of frames",
         "Simple and clearly defined in the proposal; shows processes competing for memory"],
        ["A page is identified by (PID, page)", "Page numbers shared by all processes",
         "Each process has its own address space, so page 0 of P1 and page 0 of P2 are different pages"],
        ["One stamp per frame for FIFO and LRU; evict the smallest", "A linked list or queue ordered by age or use",
         "One simple rule for both policies; finding the smallest stamp scans F frames, which is fast for lab-sized memory"],
        ["Find a page by searching the frame table (inverted page table)", "A per-process page table or a hash table",
         "Very little code and easy to check; with at most a few dozen frames a scan is fast"],
        ["Clock hand is an index into the frame array", "A separate circular linked list",
         "The frames are already an array, so the hand is just a number"],
        ["Policies only choose the victim; the engine does everything else", "Each policy keeps its own copy of memory",
         "All policies share the same memory code, so differences in results come only from the policy"],
        ["A process finishes after its last reference in the trace", "Special exit lines in the trace",
         "Keeps the trace format simple; its frames are freed for other processes"],
        ["Each process has its own window of references", "One window for the whole system",
         "Each process is judged only on its own behaviour"],
        ["Check the whole trace before running", "Check rows while running",
         "Bad input never produces half-finished results; the error names the bad row"],
        ["Save the state after every reference", "Save only the final totals",
         "Every step can be inspected and tested, at the cost of more memory"],
        ["C with only the standard library; Python only for charts", "C++; Python for everything",
         "C is the language of the lab and shows the memory structures directly; charts are much easier with matplotlib"],
    ], "Design decisions and alternatives.", [4.4, 4.4, 7.6], 8.5)
    heading("4.6 Operating-systems concepts demonstrated", 2)
    bullets([
        "**Virtual memory and demand paging**: pages are loaded only on first reference; every fault is one page-in.",
        "**Page tables and frame tables**: the frame table records which (PID, page) each frame holds; searching it gives the page-to-frame mapping (an inverted page table).",
        "**Page replacement**: FIFO, LRU and Clock with identical surrounding machinery.",
        "**Hardware bits**: the reference bit (Clock) and the dirty bit (write-back cost).",
        "**Dirty-page write-back**: counted once per dirty eviction, charged to the page owner; completion flushes counted separately.",
        "**Process lifetime and memory release**: on completion a process's frames are freed and it leaves the demand total.",
        "**Locality, working sets and thrashing**: per-process working sets, total demand vs. memory size, and a fault-rate-based warning.",
        "**Global replacement and memory competition**: one process's faults can evict another process's pages.",
        "**Belady's anomaly and stack algorithms**: reproduced and detected automatically.",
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
        f"The simulator is written in C (C11) as the program `vmsim` ({SRC_LINES} lines in {len(SRC_FILES)} source "
        f"files) plus {TEST_LINES} lines of tests [10]. It uses only the C standard library, is built with `make` (or "
        "`build.ps1` on Windows), and runs as `vmsim <command>`. Charts are drawn by a short Python script, "
        "`visualize.py`, that only reads the CSV files the simulator writes [11]. The Phase 2 prototype was written "
        "in Python; for the final submission the simulator was rewritten in C. Because the C version uses the same "
        "random number generator (Mersenne Twister [13]) and the same rules, it produces byte-identical traces and "
        "identical results on all 129 saved runs.")
    heading("5.1 Core data structures", 2)
    code('''
typedef struct { int pid; int page; char op; } Ref;   /* one trace row */

typedef struct {
    int used;         /* 0 = free frame */
    int pid, page;    /* page identity includes the PID */
    int dirty;        /* written since it was loaded */
    int referenced;   /* Clock's reference bit */
    long stamp;       /* FIFO: load time, LRU: last use time */
} Frame;

typedef struct {
    Frame *frames;    /* frame table, index = physical frame number */
    int frame_count;
    Policy policy;    /* FIFO, LRU or CLOCK */
    int hand;         /* Clock hand */
    long tick;        /* counter used for stamps */
} Memory;
''')
    heading("5.2 Fault handling in the engine", 2)
    para("The hit and fault handlers below (from `engine.c`, slightly abridged) show that policies only choose "
         "victims, while the engine loads pages and charges write-backs to the evicted page's owner:", keep=True)
    code('''
static void handle_hit(Memory *m, int index, const Ref *ref, Counters *c)
{
    c->hits++;
    if (ref->op == 'W')
        m->frames[index].dirty = 1;
    policy_hit(m, index);                  /* reference bit; LRU renews its stamp */
}

static int handle_fault(Memory *m, RunResult *r, const Ref *ref, Counters *c, Event *e)
{
    int i, index = -1;
    c->faults++;
    c->page_ins++;
    for (i = 0; i < m->frame_count && index < 0; i++)
        if (!m->frames[i].used)
            index = i;                     /* lowest free frame */
    if (index < 0) {
        Frame *old;
        index = policy_victim(m);
        old = &m->frames[index];
        if (old->dirty)                    /* charged to the page owner */
            r->counts[process_index(r, old->pid)].eviction_writebacks++;
    }
    m->frames[index].used = 1;
    m->frames[index].pid = ref->pid;
    m->frames[index].page = ref->page;
    m->frames[index].dirty = ref->op == 'W';
    policy_insert(m, index);
    return index;
}
''')
    heading("5.3 Replacement policies", 2)
    code('''
void policy_hit(Memory *m, int index)
{
    if (m->policy == LRU)
        m->frames[index].stamp = ++m->tick;          /* refresh recency */
    m->frames[index].referenced = 1;
}

void policy_insert(Memory *m, int index)
{
    m->frames[index].stamp = ++m->tick;
    m->frames[index].referenced = 1;
    if (m->policy == CLOCK)
        m->hand = (index + 1) % m->frame_count;
}

int policy_victim(Memory *m)                         /* only called when memory is full */
{
    int i, best = 0;
    if (m->policy == CLOCK) {
        while (m->frames[m->hand].referenced) {      /* second chance */
            m->frames[m->hand].referenced = 0;
            m->hand = (m->hand + 1) % m->frame_count;
        }
        return m->hand;
    }
    for (i = 1; i < m->frame_count; i++)             /* FIFO and LRU: smallest stamp */
        if (m->frames[i].stamp < m->frames[best].stamp)
            best = i;
    return best;
}
''')
    heading("5.4 Working-set analysis", 2)
    code('''
int ws_evaluate(WorkingSets *ws, int step, int stage)
{
    int i, demand = 0;
    for (i = 0; i < ws->process_count; i++)
        if (ws->procs[i].active)
            demand += working_set_size(&ws->procs[i]);          /* D */
    for (i = 0; i < ws->process_count; i++) {
        ProcessWindow *p = &ws->procs[i];
        int on;
        if (!p->seen)
            continue;
        on = p->active && p->count == ws->window                 /* full window */
             && demand > ws->frame_count                         /* D > F */
             && window_fault_rate(p) >= ws->threshold;           /* rate >= T */
        if (on != p->warning) {
            add_transition(ws, step, stage, p->pid, on, demand);
            p->warning = on;
        }
    }
    return demand;
}
''')
    heading("5.5 Correctness safeguards and error handling", 2)
    bullets([
        "**Self-checks.** After every reference the program checks (with C `assert`) that no page is loaded "
        "twice and that, for each process, hits plus faults equal references and page-ins equal faults. At "
        "the end every frame must be free. If a check fails, the program stops.",
        "**Input checks.** The program rejects an empty file, a wrong or missing header, blank rows, rows "
        "with the wrong number of fields, invalid PIDs or page numbers, and any operation other than R or W. "
        "The error message names the bad row.",
        "**Argument checks.** Frame counts and windows must be positive whole numbers, the threshold must be "
        "above 0 and at most 1, and probabilities must be between 0 and 1. Every error exits with status 2 "
        "and writes no output files.",
        "**Memory safety.** Every allocation is checked, every buffer is sized from the input, and the "
        "program compiles with `-Wall -Wextra -pedantic` without warnings.",
        "**Reproducibility metadata**: every run records the trace name, workload seed and settings, window, "
        "threshold and simulator version.",
    ])
    heading("5.6 Work completed in the final phase", 2)
    para("The Phase 2 report listed five next steps. Table {T:phase2} shows their status.", keep=True)
    table("phase2", ["Planned item (Phase 2 report)", "Status in final submission"], [
        ["1. Non-cyclic workload where FIFO, LRU and Clock differ", "Done: seeded skewed hot/cold generator (`skewed`, `custom-skewed`); added to all comparisons and a 1 to 16 frame sweep"],
        ["2. Configurable window size and fault threshold (optional)", "Done: `--window` and `--threshold` on `run` and `compare`; defaults unchanged (20, 0.50); recorded in outputs"],
        ["3. Basic Streamlit page (optional)", "Not implemented. The proposal lists it as optional; the effort went into testing and evaluation. The CLI exposes every feature"],
        ["4. Re-run all tests and experiments; finalise documents", f"Done: rewritten in C; {N_TESTS} tests pass ({GCC}, Windows 11); all results regenerated"],
        ["5. Prepare the final demonstration", "Done: `docs/DEMO.md` updated with the skewed comparison and window-sensitivity steps"],
    ], "Status of the work planned at the end of Phase 2.", [6.0, 10.4], 8.5)
    para(
        "Additional final-phase work: the rewrite of the simulator and its tests from Python to C (Python is now "
        "used only for charts), an independent Clock reference model in the tests (FIFO and LRU already had "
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
        ["List deliverables", "Source, README, design document, test report, saved traces and results, and this report are in the ZIP archive (Appendix D)"],
    ], "Proposal-review feedback and its implementation.", [6.0, 10.4], 8.5)


def experimental_setup():
    heading("6. Experimental Setup and Testing Methodology", 1)
    heading("6.1 Hardware environment", 2)
    para("All final results were produced on a laptop with an Intel Core i7-1165G7 CPU (4 cores, 8 threads, "
         "2.8 GHz base) and 16 GB of RAM. Because the simulator models memory rather than measuring it, all "
         "fault, hit and write-back counts are independent of the hardware; only the throughput figures in "
         "Table {T:bench} depend on it.")
    heading("6.2 Software environment", 2)
    para("Table {T:env} lists the software used for the final verification. The simulator uses only the C "
         "standard library (`stdio`, `stdlib`, `string`, `math`, `time`); Python with matplotlib is needed only "
         "for charts. No configuration files are required: all settings are command-line options with "
         "documented defaults.", keep=True)
    table("env", ["Component", "Version / setting"], [
        ["Operating system", OS_NAME],
        ["C compiler", f"{GCC}; flags `-std=c11 -O2 -Wall -Wextra -pedantic` (no warnings)"],
        ["Charts", f"Python {PYTHON_VERSION} with matplotlib {MPL_VERSION} (`visualize.py` only)"],
        ["Test runner", f"`test_vmsim` (own C test program): {N_TESTS} passed"],
        ["Simulator", "vmsim 2.0.0"],
    ], "Software environment.", [5.0, 11.4], 9)
    heading("6.3 Test inputs and workloads", 2)
    para("Five workloads were generated once with `vmsim generate` and saved, with their "
         "settings, under `traces/`. Every policy and frame count replays the same saved file (Table {T:workloads}).", keep=True)
    table("workloads", ["Workload", "Processes and references", "Access pattern", "Purpose"], [
        ["locality", "2 PIDs × 120", "Each PID cycles over 2 pages; writes with p = 0.30", "Good locality: fits once F ≥ 4"],
        ["pressure", "3 PIDs × 120", "Each PID cycles over 6 pages (18 total); p = 0.30", "Sustained over-commitment, thrashing warnings"],
        ["phase", "1 PID × 320", "Pages 0-1 for 80 refs, 0-7 for 160, 0-1 for 80; reads", "Warning onset and recovery (proposal requirement)"],
        ["skewed", "3 PIDs × 150", "p = 0.80 from 3 hot pages, else 1 of 9 cold pages (36 total); p_w = 0.30", "Irregular reuse that separates the policies (new)"],
        ["anomaly", "1 PID × 12", "1,2,3,4,1,2,5,1,2,3,4,5; reads", "Belady's anomaly"],
    ], "Saved workloads (seed 11, ascending-PID round-robin interleaving).", [2.0, 3.0, 6.6, 4.8], 8.5)
    heading("6.4 Test scenarios", 2)
    para(
        f"Testing is automated with {N_TESTS} tests in `tests/test_vmsim.c`, in three groups (analysis, engine "
        "and policies, files and command line). Table {T:testcats} groups them into normal, boundary and "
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
        "**Normal scenarios**: hand-calculated policy traces, multi-process traces, full workloads, CLI runs "
        "that write all output files, and comparisons between policies.",
        "**Boundary scenarios**: one frame, empty (header-only) trace, 19 vs. 20 window references, D = F vs. "
        "D > F, fault rate 9/20 vs. 10/20, completion of the last process, frame reuse after completion, "
        "probabilities 0 and 1, custom windows and thresholds at their limits.",
        "**Error scenarios**: zero-byte file, wrong/missing header, blank row, wrong field count, PID 0, "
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
        "**Faults, hits, fault rate**: system fault rate = total faults / total references (not an average of per-process rates).",
        "**Eviction write-backs**: dirty evictions (disk writes caused by replacement); **completion flushes** counted separately.",
        "**Utilisation**: occupied frames / F, sampled after each reference and before cleanup; mean and peak.",
        "**Working-set size, total demand D, window fault rate** per process and reference.",
        "**Warning metrics**: onset and clearance step, delay in references after a phase change, number of warning steps.",
        "**Correctness**: agreement with hand calculations and reference models; invariant checks on every step.",
        "**Throughput**: references simulated per second (informational).",
    ])
    heading("6.6 Reproducibility", 2)
    para("From the project root (with gcc, and Python with `requirements.txt` for charts), the following commands regenerate every "
         "trace, result, chart, this report's figures and this report:", keep=True)
    code('''
make test                                   # 60 tests (Windows: build.ps1 -Test)
sh run_demo.sh                              # traces/, results/, results/RESULTS.md (Windows: run_demo.ps1)
python docs/report/make_figures.py          # docs/report/figures/
python docs/report/build_report.py          # docs/FINAL_REPORT.docx / .pdf
''', 8.5)
    para("All randomness comes from the Mersenne Twister in `rng.c` seeded with 11, and each trace's "
         "settings are saved next to it, so a rerun on any machine yields identical traces and counts.")


def results():
    heading("7. Results", 1)
    heading("7.1 Correctness on hand-calculated cases", 2)
    para(f"All {N_TESTS} automated tests pass (the full output is in `docs/test_output.txt`). Table {{T:cases}} "
         "shows the small test cases from our proposal. For each one we worked out the answer by hand and "
         "checked that the simulator gives the same result. H = hits, M = faults, E = dirty pages written "
         "back when evicted, and C = dirty pages written back when a process finishes.", keep=True)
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
    para("Fig. {F:belady} shows Belady's anomaly. With FIFO, using 4 frames instead of 3 causes more faults "
         "(10 instead of 9), even though more memory should help. The comparison tool detects this "
         "automatically and saves it in `fifo_anomalies.json`. LRU cannot show this anomaly: it drops from "
         "10 to 8 faults. Clock also goes from 9 to 10 here; the automatic check only looks at FIFO, as the "
         "proposal specified.")
    figure("belady", "results/anomaly/fault_comparison.png", "Page faults versus frame count on the 12-reference Belady trace "
           "(`traces/anomaly.csv`) for FIFO, LRU and Clock.", 12.5)

    heading("7.2 Cyclic workloads: locality, pressure and phase", 2)
    body = []
    for name in ("locality", "pressure", "phase", "skewed", "anomaly"):
        for r in rows(f"results/{name}/comparison.csv"):
            if r["frames"] == "4":
                body.append([name, r["policy"].upper(), r["references"], r["hits"], r["faults"], pct(r["fault_rate"]),
                             r["eviction_writebacks"], r["completion_flushes"]])
    table("f4", ["Workload", "Policy", "Refs", "Hits", "Faults", "Fault rate", "Eviction writes", "Completion flushes"],
          body, "System results for all workloads with F = 4 frames.", [2.2, 1.6, 1.6, 1.6, 1.6, 2.0, 2.8, 3.0], 8,
          "llrrrrrr")
    para(
        "Table {T:f4} gives the results of every workload with 4 frames, and Fig. {F:cyclic} shows the three "
        "cyclic workloads with different numbers of frames. On cyclic workloads FIFO, LRU and Clock always "
        "give exactly the same numbers. If the loop of pages fits in memory, every reference after the first "
        "few is a hit whatever the policy. If it does not fit, every policy ends up replacing the page that "
        "is needed next, so every reference is a fault.", keep=True)
    bullets([
        "**Locality:** two processes use 4 pages in total. With 2 or 3 frames all 240 references fault; "
        "with 4 frames only the first 4 references fault.",
        "**Pressure:** 18 pages in total never fit, so every reference faults even with 8 frames.",
        "**Phase:** about half the references fault until there are 8 frames, when the 8-page middle phase fits.",
    ])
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
    para("Because the cyclic workloads give the same result for every policy, we added a skewed workload. "
         "Each process uses its 3 favourite (\"hot\") pages 80% of the time and 9 other (\"cold\") pages "
         "the rest of the time. Fig. {F:sweep} shows the results for 1 to 16 frames and Table {T:skewed} "
         "shows selected values.", keep=True)
    figure("sweep", "fig_skewed_sweep.png", "Skewed workload (450 references, 3 processes): (a) page faults and (b) "
           "dirty eviction write-backs versus frame count for each policy.", 16.4)
    table("skewed", ["F", "FIFO faults", "LRU faults", "Clock faults", "LRU saving vs FIFO", "Clock saving vs FIFO",
           "FIFO writes", "LRU writes", "Clock writes"], body,
          "Skewed workload: faults, relative savings and eviction write-backs.", [0.9, 1.6, 1.6, 1.6, 2.0, 2.0, 1.6, 1.6, 1.6], 8,
          "rrrrrrrrr")
    f16 = {p: sweep(16, p) for p in ("fifo", "lru", "clock")}
    w16 = {p: sweep(16, p, "eviction_writebacks") for p in ("fifo", "lru", "clock")}
    para(
        "With 1 or 2 frames every reference faults for all policies, because the three processes take turns "
        "and each finds its pages already replaced. From 3 to 5 frames the policies are close (within about "
        "5%). From 6 frames up, LRU always has the fewest faults, Clock is second and FIFO is worst. With 16 "
        f"frames LRU has {f16['lru']} faults, Clock {f16['clock']} and FIFO {f16['fifo']}. LRU wins because "
        "it keeps the hot pages in memory, while FIFO replaces pages by age even if they are used all the "
        "time. Clock gets most of LRU's benefit with only one bit per frame. The difference is even bigger "
        f"for disk writes: LRU writes back {w16['lru']} dirty pages and FIFO {w16['fifo']}, because the hot "
        "pages are also the ones written most often. FIFO's faults never went up as frames were added, so "
        "Belady's anomaly did not appear on this workload.")
    body = []
    for pol in ("fifo", "lru", "clock"):
        for r in rows(f"results/skewed/{pol}_F8/processes.csv"):
            body.append([pol.upper(), f"P{r['pid']}", r["references"], r["hits"], r["faults"], pct(r["hit_rate"]),
                         pct(r["fault_rate"]), r["eviction_writebacks"], r["completion_flushes"]])
        t = summary(f"results/skewed/{pol}_F8/summary.json")
        body.append([f"**{pol.upper()}**", "**System**", f"**{t['references']}**", f"**{t['hits']}**",
                     f"**{t['faults']}**", f"**{pct(t['hit_rate'])}**", f"**{pct(t['fault_rate'])}**",
                     f"**{t['eviction_writebacks']}**", f"**{t['completion_flushes']}**"])
    para("Table {T:perproc} and Fig. {F:perproc} (Appendix B) show the 8-frame run for each process. When a "
         "dirty page is replaced, the write-back is counted for the process that owns the page, not the one "
         "that caused the fault. The system rates are calculated from the total counts.", keep=True)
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
        "Table {T:phase} and Fig. {F:phase} show the warning on the phase-change workload. One process first "
        "uses 2 pages, then 8 pages, then 2 pages again, with only 4 frames.", keep=True)
    bullets([
        "**First phase (references 1 to 80):** 2 pages fit in 4 frames, so there is no warning.",
        "**Middle phase (from reference 81):** 8 pages cannot fit in 4 frames, so almost every reference "
        "faults. The warning turns on at reference 92, 12 references into the phase, once half of the last "
        "20 references are faults.",
        "**Last phase (from reference 241):** the faults stop, and the warning turns off at reference 253, "
        "once fewer than half of the last 20 references are faults.",
    ])
    para("All three policies give the same result here because the workload is cyclic.")
    body = []
    for w in (10, 20, 40):
        folder = f"results/sensitivity/lru_F4_W{w}"
        on, off = warning_steps(f"{folder}/warnings.csv")
        body.append([w, on, on - 80, off, off - 240, summary(f"{folder}/summary.json")["warning_reference_steps"]])
    para("We also tried different window sizes W (Table {T:sens}, Fig. {F:sens}).", keep=True)
    table("sens", ["Window W", "Warning on at step", "Delay into pressure", "Warning off at step", "Delay into recovery", "Warning steps"],
          body, "Window-size sensitivity: phase workload, LRU, F = 4, T = 0.50.", [2.0, 2.6, 2.8, 2.6, 2.8, 2.2], 8.5, "rrrrrr")
    figure("sens", "fig_sensitivity.png", "System warning state over time for windows of 10, 20 and 40 references "
           "(phase workload, LRU, F = 4). Dashed lines mark the phase boundaries.", 16.0)
    para("A bigger window makes the warning slower to turn on and slower to turn off: it turns on about W/2 "
         "references after the pressure starts. A small window reacts quickly but may switch on and off too "
         "often on irregular workloads; a large window is steadier but slower. On the skewed workload with "
         "8 frames the warnings switch on 11 (FIFO), 14 (LRU) and 13 (Clock) times, because its page use is "
         "irregular (Fig. {F:skewpressure}, Appendix B).")

    heading("7.5 Simulator performance", 2)
    para("Table {T:bench} shows how fast the simulator runs (best of five runs on the computer described "
         "in Section 6.1).", keep=True)
    body = [[r["policy"].upper(), r["frames"], r["references"], r["best_seconds"], f"{int(r['references_per_second']):,}"] for r in BENCH]
    table("bench", ["Policy", "Frames", "References", "Best time (s)", "References / s"], body,
          "Simulator throughput on `traces/skewed.csv` (best of five runs, including snapshots and invariant checks).",
          [2.6, 2.0, 2.6, 2.8, 3.0], 9, "lrrrr")
    rates = [int(r["references_per_second"]) for r in BENCH]
    para(f"The simulator handled between {min(rates):,} and {max(rates):,} references per second, which is "
         "plenty for the traces in this project. It is slower with more frames because it saves a copy of "
         "all frames after every reference, so that every step of a run can be inspected.")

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
        "skewed trace with 1 or 2 frames shows the extreme case where every reference faults.",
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
        f"implemented, and the Phase 2 features remain unchanged and functional. {N_TESTS} automated tests, "
        "covering normal, boundary and error scenarios, and comparing the engine against independent reference "
        "models, all pass.")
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
        "B. W. Kernighan and D. M. Ritchie, *The C Programming Language*, 2nd ed. Englewood Cliffs, NJ, USA: Prentice Hall, 1988.",
        "J. D. Hunter, \"Matplotlib: A 2D graphics environment,\" *Computing in Science & Engineering*, vol. 9, no. 3, pp. 90–95, 2007.",
        "P. J. Denning, \"Working sets past and present,\" *IEEE Transactions on Software Engineering*, vol. SE-6, no. 1, pp. 64–84, 1980.",
        "M. Matsumoto and T. Nishimura, \"Mersenne Twister: A 623-dimensionally equidistributed uniform pseudo-random number generator,\" *ACM Transactions on Modeling and Computer Simulation*, vol. 8, no. 1, pp. 3–30, 1998.",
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
    para("Table {T:cli} summarises the four commands; `vmsim --help` prints the same "
         "options with their defaults.", keep=True)
    table("cli", ["Command", "Options", "Effect"], [
        ["`generate`", "`--workload {locality,pressure,phase,skewed,anomaly,custom,custom-skewed} --out FILE.csv [--seed N] [--write-probability P] [--counts ...] [--pages ...] [--cold-pages ...] [--hot-probability P]`",
         "Writes a trace and a JSON sidecar with its settings"],
        ["`run`", "`--trace FILE --frames F --policy {fifo,lru,clock} [--out DIR] [--show-steps] [--plot] [--window W] [--threshold T]`",
         "Simulates one policy; writes summary, processes, events, pressure data, warnings, trace.txt and optional pressure chart"],
        ["`compare`", "`--trace FILE [--frames F ...] [--out DIR] [--window W] [--threshold T]`",
         "Runs all policies for each frame count; writes comparison.csv, fault_comparison.png, fifo_anomalies.json and per-run folders"],
        ["`bench`", "`--trace FILE [--out FILE.csv]`", "Times FIFO, LRU and Clock with 4 and 16 frames (best of five runs)"],
    ], "Command-line interface (`vmsim <command>`).", [2.0, 9.4, 5.0], 8.5)

    heading("Appendix B. Sample Outputs", 1)
    para("Step-by-step FIFO run on the Belady trace with four frames (`--show-steps`, abridged). Each line shows "
         "the reference, hit/fault, victim, frame contents (`*` = dirty, `r` = reference bit), demand D, warning "
         "and policy state:", keep=True)
    lines = (ROOT / "results/anomaly/fifo_F4/trace.txt").read_text(encoding="utf-8").splitlines()
    code("\n".join(l.split(" policy=")[0] for l in lines[1:13]), 7)
    para("Error handling examples:", keep=True)
    code('''
$ vmsim run --trace traces/anomaly.csv --frames 0 --policy fifo
vmsim run: error: argument --frames: must be a positive integer                (exit 2)
$ vmsim run --trace bad.csv --frames 2 --policy lru     # row 3 is "1,1,X"
vmsim run: error: CSV row 3: operation must be uppercase R or W                (exit 2)
$ vmsim run --trace traces/phase.csv --frames 4 --policy lru --threshold 1.5
vmsim run: error: argument --threshold: must be a number greater than 0 and at most 1
$ vmsim run --trace missing.csv --frames 2 --policy lru
vmsim run: error: cannot open trace file 'missing.csv'                        (exit 2)
''', 7.5)
    figure("perproc", "fig_per_process.png", "Per-process page faults on the skewed workload with F = 8 for each policy.", 12.5)
    figure("skewpressure", "results/skewed/lru_F8/pressure.png", "Skewed workload under LRU with F = 8: per-process working sets, "
           "window fault rates and the system warning. Total demand far exceeds the 8 frames for most of the run.", 15.0)

    heading("Appendix C. Automated Test List", 1)
    para("Table {T:tests} lists every automated test, grouped by the scenario category of Table {T:testcats}. "
         "Group prefixes (all in `tests/test_vmsim.c`): A = working sets and warnings, E = engine, policies and "
         "workloads, C = files and command line.", keep=True)
    cats = categorised_tests()
    table("tests", ["Category", "Count", "Tests"], [[k, len(v), ", ".join(v)] for k, v in cats.items()],
          f"All {N_TESTS} automated tests by category (all passing).", [2.0, 1.3, 13.1], 7, "lcl")

    heading("Appendix D. Submission Contents", 1)
    code('''
ICS433_Virtual_Memory/
  README.md               build, usage, file formats, team
  Makefile, build.ps1     build the simulator and tests (Linux/WSL, Windows)
  src/                    the simulator in C (vmsim.h, engine, policy, analysis, trace,
                          workload, rng, output, cli, util, main)
  tests/test_vmsim.c      60 automated tests
  visualize.py            charts and results/RESULTS.md (Python, matplotlib)
  requirements.txt        matplotlib (charts only)
  run_demo.sh, .ps1       rebuild all traces, experiments, charts and results/RESULTS.md
  traces/                 saved input traces + JSON settings (seed 11)
  results/                comparison CSVs, charts, per-run logs, RESULTS.md, benchmark,
                          environment.txt, demo_output.txt
  docs/                   FINAL_REPORT.pdf/.docx, DESIGN.md, TEST_REPORT.md, DEMO.md,
                          PROGRESS_REPORT (Phase 2), test_output.txt,
                          report/ (figure and report build scripts, figures)
''', 8)
    heading("Appendix E. Team Contributions", 1)
    para("Table {T:team} shows how the implementation and its tests were divided. Each member owned one "
         "quarter of the simulator, and every member can explain the complete program.", keep=True)
    table("team", ["Member", "KFUPM ID", "Primary implementation and tests"], [
        ["Mohammed Alzaid", "202272600", "Engine and frame state, page lookup, FIFO/LRU, process cleanup; policy, engine and invariant tests"],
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
