"""Loopback-only transport failures for B2FailureTests. No live credentials or services."""
import argparse
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

histories = {}
attempts = {}
lock = threading.Lock()
conflict = "Этот clientMessageId уже использован с другими параметрами."


def message(text, role):
    return {"messageId": str(uuid.uuid4()), "role": role, "text": text,
            "kind": "user_text" if role == "user" else "clarification",
            "data": {"missing": ["intent"]} if role == "assistant" else {}, "actions": []}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-BUBI-Simulation", "fixtures")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        dialog = self.path.rsplit("/", 1)[-1]
        if dialog.startswith("unauthorized-"):
            return self.reply(401, {})
        with lock:
            replies = list(histories.get(dialog, []))
        if dialog.startswith("slowSync-") and replies:
            time.sleep(12)
        if dialog.startswith(("previous-", "failedCreate-")):
            old = message("Предыдущий диалог", "user")
            old["messageId"] = dialog
            replies = [old]
        self.reply(200, {"conversationId": dialog, "messages": replies, "activeDraft": None})

    def do_POST(self):
        if self.path == "/bubi/v1/conversations":
            self.rfile.read(int(self.headers["Content-Length"]))
            session = self.headers.get("Authorization", "")
            if session.startswith("Bearer failedCreate-"):
                with lock:
                    first = session not in attempts
                    attempts[session] = True
                if first:
                    return self.reply(503, {})
            return self.reply(201, {"conversationId": "created-" + str(uuid.uuid4())})
        dialog = self.path.split("/")[-2]
        scenario = dialog.split("-")[0]
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with lock:
            first = dialog not in attempts
            same = attempts.setdefault(dialog, body) == body
            if scenario == "conflict":
                histories[dialog] = [message("История обновлена после конфликта", "assistant")]
        if scenario == "slowSync":
            answer = message("Готово: " + body["text"], "assistant")
            with lock:
                histories.setdefault(dialog, []).extend([message(body["text"], "user"), answer])
            return self.reply(200, answer)
        if scenario == "conflict" or not same:
            return self.reply(409, {"text": conflict})
        if first:
            if scenario == "timeout":
                # The app's POST idle timeout is 45 seconds; exceed it without sending a response.
                time.sleep(50)
                return
            if scenario == "disconnect":
                self.close_connection = True
                return
            return self.reply(503, {})
        answer = message("Ответ после повтора", "assistant")
        with lock:
            histories[dialog] = [message(body["text"], "user"), answer]
        self.reply(200, answer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18761)
    server = ThreadingHTTPServer(("127.0.0.1", parser.parse_args().port), Handler)
    server.serve_forever()
