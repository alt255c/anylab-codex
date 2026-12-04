"""Generated projects must never default to the user's interactive workspace."""
from contextlib import redirect_stdout
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from bridge.anylogic import build_paths, isolated_workspace, metric_expression, run
from projects import new_directory


class WorkspaceIsolation(unittest.TestCase):
    def test_default_builds_stay_under_the_run(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            workspace = isolated_workspace(Path(folder) / 'run')
            self.assertEqual(workspace, (Path(folder) / 'run/ide-workspace').resolve())
            os.environ['ANYLAB_IDE_WORKSPACE'] = str(workspace)
            self.assertEqual(list(build_paths('AnyLab_test')), [workspace / 'AnyLab_test_BUILD'])

    def test_explicit_workspace_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'ANYLAB_IDE_WORKSPACE': folder}):
            self.assertEqual(isolated_workspace(Path(folder) / 'run'), Path(folder).resolve())

    def test_staged_project_has_the_same_parent_as_the_published_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            destination=Path(folder).resolve()/"published"
            with new_directory(destination) as stage:
                self.assertEqual(stage.parent,destination.parent)
                (stage/"lab-plan.json").write_text("{}",encoding="utf-8")
            self.assertTrue((destination/"lab-plan.json").is_file())

    def test_metric_root_may_be_explicit_or_implicit(self):
        self.assertEqual(metric_expression("root.orders + root.errors","MODEL"),"MODEL.orders + MODEL.errors")
        self.assertEqual(metric_expression("root.orders + root.errors","root"),"root.orders + root.errors")
        self.assertEqual(metric_expression("orders.size()","MODEL"),"MODEL.orders.size()")
        self.assertEqual(metric_expression('lookup("root.orders")',"MODEL"),'MODEL.lookup("root.orders")')

    def test_java_callback_failure_finishes_unbounded_wait_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder)
            out=directory/"run"
            ide=SimpleNamespace(pid=73,poll=lambda:0)

            def prepare_failure(args, destination, result, build, token):
                log=destination/"console.log"
                log.write_text("Uncaught exception on AnyLogic model execution thread\n"
                               "java.lang.Error: Unresolved compilation problems:\n"
                               "\troot cannot be resolved or is not a field\n",encoding="utf-8")
                (destination/"started.pid").write_text("74",encoding="ascii")
                result.update(project="AnyLab_"+token,console_log=str(log))
                return destination/"input.alp"

            args=SimpleNamespace(out=out,until="finished",timeout=0,experiment="Simulation",close=True)
            with patch.dict(os.environ,{},clear=True), redirect_stdout(io.StringIO()), \
                    patch("bridge.anylogic.locate",return_value=(directory,"8.9.9")), \
                    patch("bridge.anylogic.prepare",side_effect=prepare_failure), \
                    patch("bridge.anylogic.subprocess.Popen",return_value=ide), \
                    patch("bridge.anylogic.close_run_tree",return_value=[74]) as cleanup:
                self.assertEqual(run(args),2)
            result=json.loads((out/"result.json").read_text(encoding="utf-8"))
            self.assertEqual(result["state"],"runtime_error")
            self.assertTrue(result["started"])
            self.assertFalse(result["finished"])
            self.assertIn("root cannot be resolved",result["error"])
            self.assertEqual(result["closed_runtime_pids"],[74])
            cleanup.assert_called_once()
