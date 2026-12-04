import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio_build import Lab3ReportError, build, build_steps, config_from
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


if __name__=="__main__":
    unittest.main()
