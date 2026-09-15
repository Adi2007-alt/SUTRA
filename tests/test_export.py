"""Unit tests for SUTRA result export and serialization module."""

import json
from reporting.export import (
    export_sequence_detail_json,
    export_sequence_detail_text,
    export_batch_summary_csv,
    export_comparison_json,
    export_comparison_text,
    sanitize_filename,
    COMPARISON_DISCLAIMER,
)
from core.version import SUTRA_VERSION


def sample_detail_data():
    return {
        "sequence_id": "NM_000207.3",
        "description": "Homo sapiens insulin (INS), mRNA",
        "length": 465,
        "gc_percent": 63.8710,
        "at_percent": 36.1290,
        "base_counts": {"A": 89, "C": 149, "G": 148, "T": 79},
        "ambiguous_base_count": 0,
        "melting_temp_estimate": "Wallace rule estimate: 1522.0°C",
        "reverse_complement": "GCAGTTGTTTTCCAGCTGTAGCGGAGGTCGGGGCCGCACAGACAGATAGAGCTCCAGG",
        "orf_count": 5,
        "orfs": [
            {
                "frame": 1,
                "strand": "+",
                "start": 60,
                "end": 392,
                "length": 333,
                "nt_sequence": "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGACCCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTACCTAGTGTGCGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAGGACCTGCAGGTGGGGCAGGTGGAGCTGGGCGGTGGCCCTGGTGCAGGCAGCCTGCAGCCCTTGGCCCTGGAGGGGTCCCTGCAGAAGCGTGGCATTGTGGAACAATGCTGTACCAGCATCTGCTCCCTCTACCAGCTGGAGAACTACTGCAACTAG",
                "translation": "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN*",
            }
        ],
        "codon_usage": [
            {"codon": "CTG", "amino_acid": "Leu", "count": 12, "percent": 10.81},
            {"codon": "GAG", "amino_acid": "Glu", "count": 8, "percent": 7.21},
        ],
    }


def sample_compare_data():
    return {
        "sequence_a_id": "NM_000207.3",
        "sequence_b_id": "NM_008387.5",
        "length_a": 465,
        "length_b": 485,
        "compared_length": 465,
        "matches": 122,
        "mismatches": 343,
        "percent_identity": 26.236559139784948,
        "positional_detail_included": True,
        "positional_matches": [True, False, True],
    }


# 1. Sequence detail JSON envelope
def test_export_analysis_json_envelope():
    detail = sample_detail_data()
    exported = export_sequence_detail_json(detail)

    assert exported["sutra_version"] == SUTRA_VERSION
    assert exported["export_format_version"] == "1.0"
    assert "generated_at" in exported
    assert exported["analysis_type"] == "sequence_analysis_detail"
    assert "method" in exported
    assert "assumptions" in exported and len(exported["assumptions"]) > 0
    assert "limitations" in exported
    assert "data" in exported


# 2. JSON preservation of complete detail
def test_export_analysis_json_preserves_full_detail():
    detail = sample_detail_data()
    exported = export_sequence_detail_json(detail)
    data = exported["data"]

    assert data["sequence_id"] == "NM_000207.3"
    assert data["length"] == 465
    assert data["gc_percent"] == 63.8710
    assert data["base_counts"]["A"] == 89
    assert data["ambiguous_base_count"] == 0
    assert data["melting_temp_estimate"] == "Wallace rule estimate: 1522.0°C"
    assert data["reverse_complement"].startswith("GCAGTTGT")
    assert len(data["orfs"]) == 1
    assert data["orfs"][0]["translation"].startswith("MALWMR")
    assert len(data["codon_usage"]) == 2


# 3. TXT content
def test_export_analysis_text_content():
    detail = sample_detail_data()
    txt = export_sequence_detail_text(detail)

    assert "SUTRA DNA SEQUENCE ANALYSIS REPORT" in txt
    assert f"SUTRA version: {SUTRA_VERSION}" in txt
    assert "Sequence ID: NM_000207.3" in txt
    assert "Homo sapiens insulin (INS), mRNA" in txt
    assert "Length: 465 bp" in txt
    assert "GC content: 63.8710%" in txt
    assert "Longest ORF: frame +1, position 60-392, length 333 nt" in txt
    assert "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG" in txt
    assert "CTG (Leu): 12 (10.81%)" in txt
    assert "DOCUMENTED ASSUMPTIONS & PARAMETERS" in txt
    assert "LIMITATIONS" in txt


# 4. Batch CSV headers
def test_export_batch_csv_headers():
    csv_str = export_batch_summary_csv([])
    assert csv_str.strip() == "sequence_id,length,gc_percent,at_percent,ambiguous_bases,orf_count,longest_orf_length"


# 5. Batch CSV row values
def test_export_batch_csv_row_values():
    batch = [
        {
            "sequence_id": "NM_000207.3",
            "length": 465,
            "gc_percent": 63.87,
            "at_percent": 36.13,
            "ambiguous_bases": 0,
            "orf_count": 5,
            "longest_orf_length": 333,
        },
        {
            "sequence_id": "NM_008387.5",
            "length": 485,
            "gc_percent": 60.21,
            "at_percent": 39.79,
            "ambiguous_bases": 0,
            "orf_count": 4,
            "longest_orf_length": 333,
        },
    ]
    csv_str = export_batch_summary_csv(batch)
    lines = csv_str.strip().split("\n")
    assert len(lines) == 3
    assert lines[1] == "NM_000207.3,465,63.87,36.13,0,5,333"
    assert lines[2] == "NM_008387.5,485,60.21,39.79,0,4,333"


# 6. Comparison JSON
def test_export_comparison_json_structure():
    compare = sample_compare_data()
    exported = export_comparison_json(compare)

    assert exported["sutra_version"] == SUTRA_VERSION
    assert exported["analysis_type"] == "sequence_comparison"
    assert exported["method"] == "basic positional comparison"
    assert exported["data"]["sequence_a_id"] == "NM_000207.3"
    assert exported["data"]["sequence_b_id"] == "NM_008387.5"
    assert exported["data"]["length_a"] == 465
    assert exported["data"]["length_b"] == 485
    assert exported["data"]["compared_length"] == 465
    assert exported["data"]["matches"] == 122
    assert exported["data"]["mismatches"] == 343
    assert exported["data"]["percent_identity"] == 26.236559139784948
    assert exported["data"]["positional_matches"] == [True, False, True]


# 7. Mandatory comparison disclaimer
def test_export_comparison_json_disclaimer():
    compare = sample_compare_data()
    exported = export_comparison_json(compare)

    assert "scientific_disclaimer" in exported
    assert "Basic positional comparison only" in exported["scientific_disclaimer"]
    assert "not a sequence alignment" in exported["scientific_disclaimer"]


# 8. Comparison TXT
def test_export_comparison_text_content():
    compare = sample_compare_data()
    txt = export_comparison_text(compare)

    assert "SUTRA SEQUENCE COMPARISON REPORT" in txt
    assert "Method: basic positional comparison" in txt
    assert "Sequence A: NM_000207.3 (465 nt)" in txt
    assert "Sequence B: NM_008387.5 (485 nt)" in txt
    assert "Compared Region: positions 1 to 465 (465 nt)" in txt
    assert "Matches: 122" in txt
    assert "Mismatches: 343" in txt
    assert "Positional Identity: 26.2366%" in txt
    assert "Positional Detail Included: Yes" in txt
    assert "SCIENTIFIC DISCLAIMER & LIMITATIONS" in txt
    assert "Basic positional comparison only" in txt


# 9. Unequal-length overhang notice
def test_export_comparison_text_overhang_notice():
    compare = sample_compare_data()
    txt = export_comparison_text(compare)

    assert "-- UNEQUAL LENGTH NOTICE --" in txt
    assert "Sequences differ in length (465 nt vs 485 nt)" in txt
    assert "Uncompared overhang: 20 nt in NM_008387.5." in txt


# 10. Filename sanitization
def test_sanitize_filename_standard():
    assert sanitize_filename("NM_000207.3", extension=".json") == "NM_000207.3.json"
    assert sanitize_filename("gene_report.txt", extension=".txt") == "gene_report.txt"
    assert sanitize_filename("my_sequence", default="export", extension=".txt") == "my_sequence.txt"


# 11. Malicious filename inputs
def test_sanitize_filename_malicious_cases():
    # Path traversal
    assert sanitize_filename("../../secret", extension=".json") == "secret.json"
    assert sanitize_filename("../report", extension=".txt") == "report.txt"
    # Slashes and backslashes
    assert sanitize_filename("foo/bar", extension=".json") == "foo_bar.json"
    assert sanitize_filename("foo\\bar", extension=".csv") == "foo_bar.csv"
    # CRLF header injection
    assert sanitize_filename("foo\r\nContent-Disposition: bad", extension=".txt") == "foo_Content-Disposition_bad.txt"
    # Null bytes
    assert sanitize_filename("foo\x00bar", extension=".txt") == "foo_bar.txt"
    # Empty or dots only
    assert sanitize_filename("", default="sutra_export", extension=".json") == "sutra_export.json"
    assert sanitize_filename("....", default="sutra_export", extension=".json") == "sutra_export.json"


# 12. Empty/minimal ORF data
def test_export_minimal_orf_data():
    minimal = {
        "sequence_id": "SHORT_SEQ",
        "length": 15,
        "gc_percent": 40.0,
        "at_percent": 60.0,
        "base_counts": {"A": 5, "T": 4, "G": 3, "C": 3},
        "ambiguous_base_count": 0,
        "orfs": [],
        "orf_count": 0,
        "codon_usage": [],
    }
    json_out = export_sequence_detail_json(minimal)
    assert json_out["data"]["orf_count"] == 0

    txt_out = export_sequence_detail_text(minimal)
    assert "Total ORFs found (6-frame scan): 0" in txt_out
    assert "No ORFs found matching threshold." in txt_out


# 13. Empty codon usage
def test_export_empty_codon_usage():
    detail = {
        "sequence_id": "TEST",
        "length": 30,
        "gc_percent": 50.0,
        "at_percent": 50.0,
        "base_counts": {"A": 10, "T": 5, "G": 10, "C": 5},
        "ambiguous_base_count": 0,
        "orfs": [],
        "codon_usage": [],
    }
    txt_out = export_sequence_detail_text(detail)
    assert "-- CODON USAGE" not in txt_out


# 14. Deterministic serialization
def test_export_json_deterministic():
    detail = sample_detail_data()
    res1 = export_sequence_detail_json(detail)
    res2 = export_sequence_detail_json(detail)

    # Compare everything except generated_at
    del res1["generated_at"]
    del res2["generated_at"]
    assert json.dumps(res1, sort_keys=True) == json.dumps(res2, sort_keys=True)


# 15. Batch CSV from dictionary with 'results' key
def test_export_batch_csv_from_results_dict():
    payload = {
        "results": [
            {
                "sequence_id": "SEQ_A",
                "length": 150,
                "gc_percent": 48.0,
                "at_percent": 52.0,
                "ambiguous_bases": 0,
                "orf_count": 1,
                "longest_orf_length": 100,
            }
        ]
    }
    csv_str = export_batch_summary_csv(payload)
    lines = csv_str.strip().split("\n")
    assert len(lines) == 2
    assert lines[1] == "SEQ_A,150,48.0,52.0,0,1,100"


# 16. Warnings preservation in sequence detail text
def test_export_sequence_detail_text_with_warnings():
    detail = sample_detail_data()
    detail["warnings"] = ["Sequence contains trailing ambiguous bases."]
    txt_out = export_sequence_detail_text(detail)

    assert "-- WARNINGS --" in txt_out
    assert "Warning: Sequence contains trailing ambiguous bases." in txt_out


# 17. Warnings preservation in comparison export
def test_export_comparison_with_warnings():
    compare = sample_compare_data()
    compare["warnings"] = ["Sequences have differing lengths."]

    json_out = export_comparison_json(compare)
    assert "warnings" in json_out["data"]
    assert json_out["data"]["warnings"] == ["Sequences have differing lengths."]

    txt_out = export_comparison_text(compare)
    assert "-- WARNINGS --" in txt_out
    assert "Warning: Sequences have differing lengths." in txt_out


# 18. ZIP Export: manifest and bundle creation
def test_export_analysis_zip_bundle():
    import io
    import zipfile
    from reporting.export import export_analysis_zip

    detail = sample_detail_data()
    compare = sample_compare_data()
    batch = [{"sequence_id": "SEQ_1", "length": 100, "gc_percent": 50.0, "at_percent": 50.0, "ambiguous_bases": 0, "orf_count": 1, "longest_orf_length": 90}]

    fake_png_b64 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="

    zip_bytes = export_analysis_zip(
        detail=detail,
        batch_results=batch,
        comparison=compare,
        client_images={"gc_content.png": fake_png_b64},
    )

    assert isinstance(zip_bytes, bytes)
    assert len(zip_bytes) > 0

    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        namelist = zf.namelist()
        assert "MANIFEST.json" in namelist
        assert "analysis_NM_000207.3.json" in namelist
        assert "report_NM_000207.3.txt" in namelist
        assert "batch_summary.csv" in namelist
        assert "comparison_NM_000207.3_vs_NM_008387.5.json" in namelist
        assert "comparison_NM_000207.3_vs_NM_008387.5.txt" in namelist
        assert "charts/gc_content.png" in namelist

        manifest = json.loads(zf.read("MANIFEST.json").decode("utf-8"))
        assert manifest["sutra_version"] == SUTRA_VERSION
        assert len(manifest["files"]) == 6  # 5 data reports + charts/gc_content.png


# 19. ZIP Export: empty bundle error
def test_export_analysis_zip_empty_error():
    import pytest
    from reporting.export import export_analysis_zip

    with pytest.raises(ValueError, match="Cannot create empty export bundle"):
        export_analysis_zip()

