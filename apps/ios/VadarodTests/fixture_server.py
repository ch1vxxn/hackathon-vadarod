"""Local TL1 rehearsal. All data is synthetic and disappears on restart."""
import argparse
import copy
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4

FIXTURES = Path(__file__).resolve().parents[3] / "docs/team/fixtures.json"
samples = {row["kind"]: row for row in json.loads(FIXTURES.read_text(encoding="utf-8"))}
dialog = {"conversationId": "fixture-dialog", "messages": [], "activeDraft": None}
replays = {}


def message(kind, text=None):
    row = copy.deepcopy(samples[kind])
    row.update(messageId=str(uuid4()), traceId=str(uuid4()))
    if text is not None:
        row["text"] = text
    return row


class Demo(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-BUBI-Simulation", "fixtures")
        self.end_headers()
        self.wfile.write(data)

    def problem(self, status, code, text):
        row = message("error", text)
        row["data"] = {"code": code}
        if code == "STALE_VERSION":
            row["data"]["currentDraft"] = dialog["activeDraft"]
        self.reply(status, row)

    def allowed(self):
        if hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + token):
            return True
        self.problem(401, "SESSION", "Проверьте токен симуляции.")
        return False

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/bubi/v1/conversations/" + dialog["conversationId"]:
            self.reply(200, dialog)
        else:
            self.problem(404, "NOT_FOUND", "Диалог недоступен.")

    def do_POST(self):
        if not self.allowed():
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/bubi/v1/conversations" and body == {}:
                self.reply(201, {"conversationId": dialog["conversationId"]})
                return
            is_chat = self.path == "/bubi/v1/conversations/" + dialog["conversationId"] + "/messages"
            is_decision = self.path.startswith("/bubi/v1/drafts/") and self.path.endswith("/decision")
            if not (is_chat or is_decision):
                self.problem(404, "NOT_FOUND", "Ресурс недоступен.")
                return
            key = body["clientMessageId" if is_chat else "actionId"]
            if key in replays:
                path, original, response = replays[key]
                if original == body and path == self.path:
                    self.reply(200, response)
                else:
                    self.problem(409, "KEY_CONFLICT", "Запрос с таким ключом уже обработан.")
                return
            if body["channel"] not in ("IOS", "WEB"):
                raise ValueError()
            if is_chat:
                text = body["text"].strip()
                if not text:
                    raise ValueError()
                row = self.chat(text, key)
            else:
                draft = dialog["activeDraft"]
                if not draft or unquote(self.path.split("/")[-2]) != draft["draftId"]:
                    self.problem(404, "NOT_FOUND", "Черновик закрыт.")
                    return
                if draft["version"] != body["version"]:
                    self.problem(409, "STALE_VERSION", "Карточка обновлена. Проверьте сумму.")
                    return
                if body["decision"] not in ("confirm", "cancel"):
                    raise ValueError()
                confirm = body["decision"] == "confirm"
                row = message("payment_status", "Симуляция: поручение принято." if confirm else "Черновик отменён.")
                row["data"]["draftId"] = draft["draftId"]
                if not confirm:
                    row["data"].update(status="cancelled", documentId=None)
                dialog["activeDraft"] = None
            dialog["messages"].append(row)
            replays[key] = (self.path, body, row)
            self.reply(200, row)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.problem(400, "INVALID", "Проверьте параметры запроса.")

    def chat(self, text, key):
        dialog["messages"].append(dict(messageId=key, traceId=None, role="user", kind="user_text", text=text, data={}, actions=[]))
        if any(word in text.lower() for word in ("черновик", "оплат", "платёж")) and "найди" not in text.lower():
            row = message("draft")
            previous = dialog["activeDraft"]
            if previous:
                row["data"] = copy.deepcopy(samples["error"]["data"]["currentDraft"])
                row["data"].update(draftId=previous["draftId"], version=previous["version"] + 1)
            else:
                row["data"]["draftId"] = str(uuid4())
            dialog["activeDraft"] = row["data"]
        else:
            row = message("search_result")
        return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    token = os.environ.get("BUBI_FIXTURE_TOKEN")
    if not token:
        parser.error("Set BUBI_FIXTURE_TOKEN to a temporary test value.")
    HTTPServer((args.bind, args.port), Demo).serve_forever()
