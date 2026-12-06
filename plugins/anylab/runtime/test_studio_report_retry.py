import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio_build import Lab3ReportError, StageDone, build, build_steps, config_from, early_report_structure
from studio_codex import AssistantHandoff
from studio_web import Jobs, run_job


class RepeatBuildTests(unittest.TestCase):
    def test_repeat_starts_full_build_in_new_directory(self):
        config=config_from({"lab":"6","student":"Студент","group":"Группа","tanks":False,"seed":123,
                            "model_language":"ja","report_language":"en",
                            "video_plans":{"6.2":[{"title":"План","duration":8,"action":{"tab":"2d"}}]}})
        with TemporaryDirectory() as directory:
            jobs=Jobs(directory)
            source=jobs.root/("a"*32)
            source.mkdir()
            status_path=source/"Статус.json"
            original=json.dumps({"id":source.name,"state":"complete","mode":"full","config":config,
                                 "native_approval":True,"steps":{"models":{"state":"done"}}})
            status_path.write_text(original,encoding="utf-8")
            checkpoint=source/"Результат"
            checkpoint.mkdir()
            (checkpoint/"Комплект.zip").write_bytes(b"original")
            with patch("studio_web.BuildProcess") as worker, patch("studio_web.threading.Thread"):
                new=jobs.begin(None,"full",repeat_from=source.name)
                with self.assertRaisesRegex(RuntimeError,"текущей сборки"):
                    jobs.begin(None,"full",repeat_from=source.name)
            self.assertNotEqual(new["id"],source.name)
            self.assertEqual(new["config"],config)
            self.assertEqual(new["mode"],"full")
            self.assertNotIn("steps",new)
            self.assertNotIn("stage",new)
            self.assertFalse((jobs.root/new["id"]/"Результат").exists())
            self.assertEqual(status_path.read_text(encoding="utf-8"),original)
            self.assertEqual((checkpoint/"Комплект.zip").read_bytes(),b"original")
            self.assertIn(new["id"],worker.call_args.args[0][-1])


class Lab3ReportRetryTests(unittest.TestCase):
    def retry_after_report_error(self, error, *, first_stage="report"):
        with TemporaryDirectory() as directory:
            jobs=Jobs(directory)
            key="a"*32
            path=Path(directory)/key/"Статус.json"
            path.parent.mkdir()
            config={"lab":"3"}
            steps=dict(build_steps(config,"full"))
            stage_records={step:{"state":"done" if step not in {"report","archive"} else "pending"}
                           for step in steps}
            path.write_text(json.dumps({"id":key,"state":"running","mode":"full","config":config,
                                        "native_approval":True,"steps":stage_records}),encoding="utf-8")

            def fail(*args, **kwargs):
                kwargs["progress"](first_stage,"active")
                raise error

            with (
                patch("studio_web.sys.stdin",SimpleNamespace(buffer=io.BytesIO(b"1"))),
                patch("studio_web.build",side_effect=fail),
            ):
                run_job(path)
            failed=jobs.presentation(jobs.status(key))
            self.assertEqual(failed["message"],str(error))
            self.assertIn(str(error),failed["diagnostic"])
            self.assertEqual({step["key"]:step["state"] for step in failed["steps"]},
                             {**{step:"done" for step in steps},"report":"failed","archive":"pending"})
            with patch("studio_web.BuildProcess"),patch("studio_web.threading.Thread"):
                retried=jobs.begin(None,"full",key)
            self.assertEqual(retried["stage"],"report")
            return retried["retry"]

    def test_validation_error_passes_its_diagnostic_to_report_only(self):
        error=Lab3ReportError("Таблица 4 · отсутствуют измеренные экстремумы",refresh_payload=True)
        retry=self.retry_after_report_error(error)
        self.assertEqual(retry["report_issue"],str(error))
        self.assertFalse(retry.get("reuse_report_payload"))

    def test_export_error_after_archive_requires_report_only(self):
        retry=self.retry_after_report_error(Lab3ReportError("PDF не соответствует экспорту DOCX"),
                                            first_stage="archive")
        self.assertTrue(retry["reuse_report_payload"])
        self.assertNotIn("report_issue",retry)

    def test_completed_report_repair_uses_one_targeted_codex_pass(self):
        error=Lab3ReportError("Рисунок 13 · нужен 3D-кадр",refresh_payload=True)
        config={"lab":"3","speed":0,"idea":"","codex":{}}
        with TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"Настройки.json").write_text(json.dumps(config),encoding="utf-8")
            work=root/"Рабочие файлы"/"Задание Codex"
            work.mkdir(parents=True)
            (work/"Содержимое отчёта.json").write_text("{}",encoding="utf-8")
            retry={"message":"","refresh":False,"reuse_report_payload":True}
            with (
                patch("studio_build.config_from",return_value=config),
                patch("studio_build.assemble_lab3_report",side_effect=error) as assemble,
                patch("studio_codex.do_early_lab") as codex,
            ):
                with self.assertRaisesRegex(Lab3ReportError,"нужен 3D-кадр"):
                    build(config,root,stage="report",retry=retry)
            self.assertEqual(assemble.call_count,2)
            codex.assert_called_once()
            self.assertEqual(codex.call_args.kwargs["stage"],"report")
            self.assertEqual(codex.call_args.args[-1]["report_issue"],str(error))


class BuildDiagnosticTests(unittest.TestCase):
    def test_diagnostic_preserves_chained_error_and_full_codex_reply(self):
        lines="Длинный вывод\n" * 150 + "Последняя строчка"
        with TemporaryDirectory() as directory:
            jobs=Jobs(directory)
            key="b"*32
            path=jobs.root/key/"Статус.json"
            path.parent.mkdir()
            status={"id":key,"state":"running","message":"Проверка процесса","mode":"full",
                    "config":{"lab":"2","variant":"4"},
                    "steps":{"assignment":{"state":"done"},"2.1":{"state":"active"}}}
            path.write_text(json.dumps(status),encoding="utf-8")

            def fail(*args, **kwargs):
                try:
                    raise ValueError("Исходная ошибка")
                except ValueError as cause:
                    raise AssistantHandoff("Запрос", "Этап не завершён", details=lines) from cause

            with patch("studio_web.sys.stdin",SimpleNamespace(buffer=io.BytesIO(b"1"))), \
                    patch("studio_web.build",side_effect=fail):
                run_job(path)
            presented=jobs.presentation(jobs.status(key))
            for text in ("ЛР2, вариант 4", "2.1", "Исходная ошибка", "Проверка процесса", lines):
                self.assertIn(text,presented["diagnostic"])
            self.assertEqual(presented["assistant_request"],"Запрос")

    def test_old_builds_still_show_saved_error(self):
        with TemporaryDirectory() as directory:
            jobs=Jobs(directory)
            status={"id":"c"*32,"state":"error","message":"Старая ошибка","config":{"lab":"2"}}
            self.assertIn("Старая ошибка",jobs.presentation(status)["diagnostic"])


class EarlyReportStructureTests(unittest.TestCase):
    def test_blank_paragraphs_are_optional_but_table_shape_and_captions_are_required(self):
        from docx import Document

        reference=Document()
        reference.add_paragraph("Задача №1")
        blank=reference.add_paragraph()
        caption=reference.add_paragraph("Таблица 1 – Измерения")
        table=reference.add_table(rows=2, cols=2)
        expected=early_report_structure(reference)
        blank._p.getparent().remove(blank._p)
        self.assertEqual(early_report_structure(reference),expected)
        caption.text="Таблица 2 – Измерения"
        self.assertNotEqual(early_report_structure(reference),expected)
        caption.text="Таблица 1 – Измерения"
        table.add_row()
        self.assertNotEqual(early_report_structure(reference),expected)

    def test_report_retry_reuses_valid_docx_and_pdf_without_calling_codex(self):
        config={"lab":"1","speed":0,"idea":"","codex":{}}
        with TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"Настройки.json").write_text(json.dumps(config),encoding="utf-8")
            with (
                patch("studio_build.config_from",return_value=config),
                patch("studio_build.validate_early_report") as validate,
                patch("studio_codex.do_early_lab") as codex,
            ):
                with self.assertRaises(StageDone):
                    build(config,root,stage="report",retry={"reuse_report_documents":True})
            codex.assert_not_called()
            validate.assert_called_once()


if __name__=="__main__":
    unittest.main()
