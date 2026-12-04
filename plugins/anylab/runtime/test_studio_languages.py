import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

from studio_languages import localize_document, localize_models
from studio_video_editor import default_plan, normalize_plans


class StudioLanguageTests(unittest.TestCase):
    def test_localizes_model_caption_and_format_without_rewriting_java(self):
        source = (
            '<AnyLogicWorkspace><Model><Name>АЗС</Name><Text><Name>caption</Name><Text>Колонка</Text>'
            '<TextCode>String.format(java.util.Locale.forLanguageTag("ru"),"%.1f л",value)</TextCode>'
            '<Font><Name>SansSerif</Name></Font></Text><JavaClass><Text>int счётчик;</Text></JavaClass>'
            '</Model></AnyLogicWorkspace>'
        )
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "model.alp"
            path.write_text(source, encoding="utf-8")
            with patch("studio_languages.translation_table", return_value={"Колонка": "給油機", "%.1f л": "%.1f L"}):
                localize_models({"6.2":path}, {"model_language":"ja"}, Path(work), lambda _:None)
            edited = path.read_text(encoding="utf-8")
        for token in ("給油機", "Yu Gothic", 'forLanguageTag("ru"),"%.1f L",value',
                      "<Name>АЗС</Name>", "<Text>int счётчик;</Text>"):
            self.assertIn(token, edited)

    def test_report_preserves_breaks_and_emphasis(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        label = paragraph.add_run("Результат")
        label.bold = True
        paragraph.add_run().add_break()
        paragraph.add_run("Значение")
        with patch("studio_languages.translation_table", return_value={"Результат":"Result", "Значение":"Value"}):
            localize_document(doc, {"report_language":"en"}, None)
        self.assertEqual(paragraph.text, "Result\nValue")
        self.assertTrue(label.bold)

    def test_previous_cues_and_delayed_cues_are_compatible(self):
        import copy
        default = copy.deepcopy(default_plan("6.2"))
        cue = default[2]["triggers"][0]
        self.assertNotIn("delay", normalize_plans({"6.2":default}, ["6.2"])["6.2"][2]["triggers"][0])
        cue["delay"] = 0.6
        self.assertEqual(normalize_plans({"6.2":default}, ["6.2"])["6.2"][2]["triggers"][0]["delay"], 0.6)
