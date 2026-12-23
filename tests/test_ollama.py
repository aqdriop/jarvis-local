import subprocess
import threading
import unittest
from unittest import mock

from nova import ollama_client as oc
from tests.helpers import FakeOllama


class FakeProcess:
    def __init__(self):
        self.code = None
        self.terminated = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated, self.code = True, 0

    def kill(self):
        self.terminate()

    def wait(self, timeout=None):
        return self.code


class ServerTests(unittest.TestCase):
    def test_external_server_is_never_stopped(self):
        fake = FakeOllama()
        self.addCleanup(fake.close)
        popen = mock.Mock()
        server = oc.OllamaServer(oc.OllamaClient(fake.url), popen=popen)
        self.assertEqual(server.ensure_running(), oc.EXTERNAL)
        server.stop()
        popen.assert_not_called()
        self.assertTrue(server.client.is_alive())

    def test_starts_hidden_and_stops_only_its_process(self):
        client = oc.OllamaClient("http://localhost:11434")
        process = FakeProcess()
        popen = mock.Mock(return_value=process)
        server = oc.OllamaServer(client, popen=popen)
        with mock.patch.object(client, "is_alive", side_effect=[False, False, True]), \
                mock.patch.object(server, "find_executable", return_value="ollama"):
            self.assertEqual(server.ensure_running(), oc.OWNED)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], ["ollama", "serve"])
        for stream in ("stdin", "stdout", "stderr"):
            self.assertEqual(kwargs[stream], subprocess.DEVNULL)
        self.assertEqual(kwargs["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(kwargs["env"]["OLLAMA_NO_CLOUD"], "1")
        server.stop()
        self.assertTrue(process.terminated)

    def test_startup_timeout_kills_the_process(self):
        client = oc.OllamaClient()
        process = FakeProcess()
        server = oc.OllamaServer(client, startup_timeout=1, popen=mock.Mock(return_value=process))
        with mock.patch.object(client, "is_alive", return_value=False), \
                mock.patch.object(server, "find_executable", return_value="ollama"):
            self.assertEqual(server.ensure_running(), oc.STOPPED)
        self.assertIn("no respondió", server.error)
        self.assertTrue(process.terminated)

    def test_not_installed(self):
        client = oc.OllamaClient()
        server = oc.OllamaServer(client)
        with mock.patch.object(client, "is_alive", return_value=False), \
                mock.patch.object(server, "find_executable", return_value=None):
            self.assertEqual(server.ensure_running(), oc.STOPPED)
        self.assertIn("No se encontró Ollama", server.error)


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        self.client = oc.OllamaClient(self.fake.url)

    def test_cloud_models_are_hidden_and_refused(self):
        self.fake.models += [{"name": "gpt-oss:120b-cloud"}, {"name": "x:latest", "remote_host": "https://o.com"}]
        self.assertEqual(self.client.list_models(), ["qwen2.5:1.5b"])
        with self.assertRaises(oc.OllamaError):
            self.client.chat("qwen3:cloud", [], threading.Event())
        self.assertEqual(self.fake.requests, [])

    def test_only_loopback(self):
        with self.assertRaises(oc.OllamaError):
            oc.OllamaClient("http://ollama.example.com")

    def test_chat_and_pull(self):
        self.assertEqual(self.client.chat("qwen2.5:1.5b", [], threading.Event()), "Hola desde la IA.")
        progress = []
        self.client.pull("qwen2.5:1.5b", threading.Event(), progress.append)
        self.assertEqual(progress, ["pulling 50%", "success"])

    def test_truncated_answer_is_an_error(self):
        self.fake.complete = False
        with self.assertRaisesRegex(oc.OllamaError, "incompleta"):
            self.client.chat("qwen2.5:1.5b", [], threading.Event())

    def test_cancel(self):
        self.fake.delay = 2
        cancel = threading.Event()
        threading.Timer(0.3, cancel.set).start()
        with self.assertRaises(oc.Cancelled):
            self.client.chat("qwen2.5:1.5b", [], cancel)


if __name__ == "__main__":
    unittest.main()
