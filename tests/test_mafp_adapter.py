"""Tests for mafp_adapter.convert, the validating normalizer
between MAFP --format json output and the-sword's import file.

The adapter's contract: required fields are validated and any
drift fails loudly (SystemExit); the screening caveat is attached
as a top level field; pairs pass through unchanged; pairs_scored
is recomputed from the pairs actually present.
"""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import mafp_adapter


def sample_doc():
    return {
        "tool": "Mergers and Acquisitions For Peace",
        "version": "1.0.0",
        "sector": "defense",
        "pairs_scored": 99,
        "score_note": "screening scores, 0 to 100",
        "pairs": [
            {"acquirer": "ACQ", "target": "TGT", "screening_score": 42.5,
             "gap_concepts_top": ["accessory"]},
            {"acquirer": "ACQ2", "target": "TGT2", "screening_score": 10.0,
             "gap_concepts_top": []},
        ],
    }


class TestMafpAdapter(unittest.TestCase):
    def convert_doc(self, doc):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "mafp.json")
            dst = os.path.join(td, "pairs.json")
            with open(src, "w") as f:
                json.dump(doc, f)
            out = mafp_adapter.convert(src, dst)
            with open(dst) as f:
                written = json.load(f)
            return out, written

    def test_valid_document_converts_with_caveat(self):
        out, written = self.convert_doc(sample_doc())
        self.assertEqual(written["screening_caveat"], mafp_adapter.CAVEAT)
        self.assertEqual(out["screening_caveat"], mafp_adapter.CAVEAT)

    def test_pairs_pass_through_unchanged_and_count_recomputed(self):
        doc = sample_doc()
        out, _written = self.convert_doc(doc)
        self.assertEqual(out["pairs"], doc["pairs"])
        self.assertEqual(out["pairs_scored"], 2)

    def test_missing_top_level_field_fails_loudly(self):
        doc = sample_doc()
        del doc["sector"]
        with self.assertRaises(SystemExit):
            self.convert_doc(doc)

    def test_unexpected_tool_field_fails_loudly(self):
        doc = sample_doc()
        doc["tool"] = "Some Other Tool"
        with self.assertRaises(SystemExit):
            self.convert_doc(doc)

    def test_pair_missing_field_fails_loudly(self):
        doc = sample_doc()
        del doc["pairs"][1]["screening_score"]
        with self.assertRaises(SystemExit):
            self.convert_doc(doc)


if __name__ == "__main__":
    unittest.main()
