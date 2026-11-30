import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from vmsim.cli import main
from vmsim.engine import simulate
from vmsim.traceio import read_trace, write_trace
from vmsim.model import Reference
from vmsim.workloads import cyclic_workload
from vmsim.experiments import find_fifo_increases


class IOTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def read_text(self, text):
        path = self.root / "input.csv"
        path.write_text(text, encoding="utf-8")
        return read_trace(path)

    def quiet_main(self, args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main(args)

    def test_header_only(self):
        self.assertEqual(self.read_text("pid,page,op\n"), [])

    def test_missing_wrong_headers(self):
        for text in ["", "PID,page,op\n", "pid,page,op,extra\n", "1,0,R\n"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.read_text(text)

    def test_invalid_rows(self):
        for row in ["\n", "1,0\n", "1,0,R,extra\n", "0,0,R\n", "-1,0,R\n",
                    "1,-1,R\n", "1,0,X\n", "1,0,r\n", "1.5,0,R\n", "1, 0,R\n",
                    "one,0,R\n", '1,0,"R\n']:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.read_text("pid,page,op\n" + row)

    def test_csv_roundtrip(self):
        refs = [Reference(1, 0), Reference(2, 7, "W")]
        path = self.root / "trace.csv"
        write_trace(path, refs)
        self.assertEqual(read_trace(path), refs)

    def test_generator_reproducible(self):
        a = cyclic_workload([30, 20], [2, 4], seed=11)
        self.assertEqual(a, cyclic_workload([30, 20], [2, 4], seed=11))
        self.assertNotEqual(a, cyclic_workload([30, 20], [2, 4], seed=12))

    def test_generator_unequal_lifetimes(self):
        r = cyclic_workload([2, 4], [2, 3], write_probability=0)
        self.assertEqual([x.pid for x in r], [1, 2, 1, 2, 2, 2])
        self.assertTrue(all(x.op == "R" for x in r))
        self.assertTrue(all(x.op == "W" for x in cyclic_workload([3], [2], write_probability=1)))

    def test_generator_invalid_settings(self):
        for counts, pages, probability in [([], [], .3), ([2], [0], .3), ([0], [2], .3),
                                           ([2, 3], [2], .3), ([2], [2], 1.1)]:
            with self.subTest(counts=counts, pages=pages, probability=probability), self.assertRaises(ValueError):
                cyclic_workload(counts, pages, write_probability=probability)

    def test_cli_run_writes_outputs(self):
        source = self.root / "input.csv"
        source.write_text("pid,page,op\n1,0,W\n1,1,R\n")
        out = self.root / "output"
        self.assertEqual(self.quiet_main(["run", "--trace", str(source), "--frames", "1", "--policy", "fifo", "--out", str(out)]), 0)
        s = json.loads((out / "summary.json").read_text())
        self.assertEqual(s["eviction_writebacks"], 1)
        for name in ["events.csv", "warnings.csv", "processes.csv", "summary.csv", "trace.txt"]:
            self.assertTrue((out / name).is_file())

    def test_invalid_trace_creates_no_partial_output(self):
        source = self.root / "bad.csv"
        source.write_text("pid,page,op\n1,0,R\n1,1,X\n")
        out = self.root / "output"
        with self.assertRaises(SystemExit) as error:
            self.quiet_main(["run", "--trace", str(source), "--frames", "2", "--policy", "lru", "--out", str(out)])
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(out.exists())

    def test_cli_rejects_invalid_frames(self):
        for f in ["0", "-2", "1.5"]:
            with self.subTest(frames=f), self.assertRaises(SystemExit) as error:
                self.quiet_main(["run", "--trace", "unused.csv", "--frames", f, "--policy", "fifo"])
            self.assertEqual(error.exception.code, 2)

    def test_cli_generate_custom_metadata(self):
        out = self.root / "custom.csv"
        self.quiet_main(["generate", "--workload", "custom", "--counts", "3", "5",
                         "--pages", "2", "4", "--out", str(out)])
        self.assertEqual(len(read_trace(out)), 8)
        self.assertEqual(json.loads(out.with_suffix(".json").read_text())["seed"], 11)

    def test_cli_generate_extension_validation(self):
        with self.assertRaises(SystemExit):
            self.quiet_main(["generate", "--workload", "phase", "--out", str(self.root / "wrong.json")])

    def test_empty_run_files(self):
        source = self.root / "empty.csv"
        source.write_text("pid,page,op\n")
        out = self.root / "empty_run"
        self.quiet_main(["run", "--trace", str(source), "--frames", "2", "--policy", "clock", "--out", str(out)])
        self.assertIn("N/A", (out / "summary.csv").read_text())
        self.assertTrue((out / "events.csv").read_text().startswith("step,pid,page"))

    def test_cli_generate_skewed_presets(self):
        out = self.root / "skewed.csv"
        self.assertEqual(self.quiet_main(["generate", "--workload", "skewed", "--out", str(out)]), 0)
        self.assertEqual(len(read_trace(out)), 450)
        meta = json.loads(out.with_suffix(".json").read_text())
        self.assertEqual((meta["workload"], meta["hot_probability"]), ("skewed", 0.8))
        custom = self.root / "custom_skewed.csv"
        self.quiet_main(["generate", "--workload", "custom-skewed", "--counts", "10", "6",
                         "--pages", "2", "3", "--cold-pages", "4", "0", "--hot-probability", "0.5",
                         "--out", str(custom)])
        self.assertEqual(len(read_trace(custom)), 16)

    def test_cli_custom_skewed_requires_cold_pages(self):
        with self.assertRaises(SystemExit) as error:
            self.quiet_main(["generate", "--workload", "custom-skewed", "--counts", "5",
                             "--pages", "2", "--out", str(self.root / "x.csv")])
        self.assertEqual(error.exception.code, 2)

    def test_cli_window_and_threshold_recorded(self):
        source = self.root / "input.csv"
        source.write_text("pid,page,op\n" + "".join(f"1,{i % 3},R\n" for i in range(12)))
        out = self.root / "output"
        self.quiet_main(["run", "--trace", str(source), "--frames", "2", "--policy", "lru",
                         "--window", "4", "--threshold", "0.75", "--out", str(out)])
        s = json.loads((out / "summary.json").read_text())
        self.assertEqual((s["window"], s["fault_threshold"]), (4, 0.75))
        self.assertEqual(s["settings"]["working_set_window"], 4)
        self.assertGreater(s["warning_reference_steps"], 0)

    def test_cli_rejects_invalid_analysis_settings(self):
        for option, value in [("--window", "0"), ("--window", "x"), ("--threshold", "0"),
                              ("--threshold", "1.5"), ("--threshold", "abc")]:
            with self.subTest(option=option, value=value), self.assertRaises(SystemExit) as error:
                self.quiet_main(["run", "--trace", "unused.csv", "--frames", "2",
                                 "--policy", "fifo", option, value])
            self.assertEqual(error.exception.code, 2)

    def test_anomaly_detection_adjacent_sorted_counts(self):
        rows = [{"policy": "fifo", "frames": 4, "faults": 10},
                {"policy": "fifo", "frames": 3, "faults": 9},
                {"policy": "lru", "frames": 3, "faults": 11}]
        self.assertEqual(find_fifo_increases(rows), [
            {"smaller_frames": 3, "larger_frames": 4, "smaller_faults": 9, "larger_faults": 10}])


if __name__ == "__main__":
    unittest.main()
