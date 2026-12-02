import Foundation

@main
struct FixtureChecks {
    private static func requireDraft(_ draft: Draft?) throws -> Draft {
        guard let draft else { throw CocoaError(.coderValueNotFound) }
        return draft
    }

    static func main() throws {
        let bytes = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
        let decoder = JSONDecoder()
        let rows = try decoder.decode([Message].self, from: bytes)
        let raw = try JSONSerialization.jsonObject(with: bytes) as? [[String: Any]]
        precondition(rows.count == raw?.count && rows.count >= 9)
        for row in rows {
            if case .unknown = row.payload { preconditionFailure("Missing decoder for " + row.kind) }
        }
        guard case let .draft(draft) = rows[2].payload,
              case let .search(items) = rows[1].payload,
              case let .forecast(forecast) = rows[3].payload,
              case let .error(problem) = rows[6].payload else { preconditionFailure() }
        precondition(draft.amount == "1000.00" && draft.commission == nil)
        precondition(items.first?.amount == "840.50" && forecast.remaining == "23050.00")
        precondition(rows[3].forecast?.remaining == forecast.remaining)
        precondition(rows[2].forecast == nil)
        guard var simulatedDraft = raw?[2]["data"] as? [String: Any] else { preconditionFailure() }
        simulatedDraft["simulation"] = true
        simulatedDraft["recipientUnp"] = "190000000"
        simulatedDraft["recipientBic"] = "TESTBY2X"
        let decodedSimulation = try decoder.decode(Draft.self, from: JSONSerialization.data(withJSONObject: simulatedDraft))
        precondition(decodedSimulation.simulation == true && decodedSimulation.recipientUnp == "190000000")
        precondition(decodedSimulation.recipientBic == "TESTBY2X")
        let revised = try requireDraft(problem.currentDraft)
        precondition(revised.version == 2)
        let changes = revised.changes(from: draft)
        precondition(changes.contains("Версия: 1 → 2"))
        precondition(changes.contains("Сумма: " + draft.amount + " " + draft.currency
                                      + " → " + revised.amount + " " + revised.currency))
        precondition(revised.changes(from: revised).isEmpty)
        let extended = try decoder.decode(Forecast.self, from: Data("""
        {
          "asOf":"2026-12-01","until":"2026-12-02","currency":"BYN",
          "balance":"18.00","remaining":"-82.00","commission":null,
          "items":[{"date":"2026-12-01","amount":"100.00","source":"user","estimated":true}],
          "firstDeficit":{"date":"2026-12-01","amount":"82.00"},
          "unknownExpenses":["Аренда"],
          "incomeScenario":{"items":[],"remaining":"38.00","firstDeficit":null}
        }
        """.utf8))
        precondition(extended.account == nil && extended.items.first?.estimated == true)
        precondition(extended.firstDeficit?.amount == "82.00" && extended.incomeScenario?.remaining == "38.00")
        precondition(extended.unknownExpenses == ["Аренда"])
        let empty = try decoder.decode(Conversation.self, from: Data(#"{"conversationId":"c","messages":[],"activeDraft":null}"#.utf8))
        precondition(empty.activeDraft == nil)
        let future = try decoder.decode(Message.self, from: Data(#"{"messageId":"m","traceId":"t","role":"assistant","kind":"future","text":"Текст сервера","data":[1],"actions":["confirm"]}"#.utf8))
        precondition(future.text == "Текст сервера" && future.allowedActions.isEmpty)
        let reply = try decoder.decode(Message.self, from: Data(#"{"messageId":"m","traceId":"t","role":"assistant","kind":"assistant_text","text":"Привет","data":{},"actions":[]}"#.utf8))
        guard case .assistant = reply.payload else { preconditionFailure("assistant_text") }
        let partial = try decoder.decode(Message.self, from: Data(#"{"messageId":"m","traceId":"t","role":"assistant","kind":"forecast","text":"Текст сохранён","data":{},"actions":[]}"#.utf8))
        guard case .unknown = partial.payload else { preconditionFailure("Expected fallback payload") }
        precondition(partial.text == "Текст сохранён")
        if let mixed = rows.first(where: { row in
            if case let .legal(answer) = row.payload { return answer.forecast != nil }
            return false
        }), case let .legal(answer) = mixed.payload {
            precondition(!answer.citations.isEmpty && answer.forecast?.remaining.isEmpty == false)
        }

        let ref = APIClient.DraftRef.forReply("Да, подтверждаю!", draft: draft)
        precondition(ref?.draftId == draft.draftId && ref?.version == draft.version)
        precondition(APIClient.DraftRef.forReply("Когда платить налог?", draft: draft) == nil)
        let request = APIClient.Outgoing(clientMessageId: UUID(), text: "Да", draftRef: ref)
        let encoded = try JSONEncoder().encode(request)
        let decoded = try decoder.decode(APIClient.Outgoing.self, from: encoded)
        let fields = try JSONSerialization.jsonObject(with: encoded) as? [String: Any]
        precondition(decoded.clientMessageId == request.clientMessageId && decoded.draftRef == ref)
        precondition(fields?["channel"] as? String == "IOS" && fields?["inputMode"] as? String == "text")
        let dictated = APIClient.Outgoing(clientMessageId: UUID(), text: "Да", draftRef: ref, inputMode: .voice)
        let voiceData = try JSONEncoder().encode(dictated)
        let voiceFields = try JSONSerialization.jsonObject(with: voiceData) as? [String: Any]
        let retried = try decoder.decode(APIClient.Outgoing.self, from: voiceData)
        precondition(voiceFields?["inputMode"] as? String == "voice" && voiceFields?["draftRef"] == nil)
        precondition(retried.clientMessageId == dictated.clientMessageId && retried.inputMode == .voice && retried.draftRef == nil)
        let decision = APIClient.Decision(actionId: UUID(), version: draft.version, decision: "confirm")
        let restored = try decoder.decode(APIClient.Decision.self, from: JSONEncoder().encode(decision))
        precondition(restored.actionId == decision.actionId && restored.version == decision.version)
        Swift.print("TL1: decoded", rows.count, "fixtures; message fallbacks and payment request round trips passed")
    }
}
