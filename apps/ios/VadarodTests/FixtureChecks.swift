import Foundation

@main
struct FixtureChecks {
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
        precondition(problem.currentDraft?.version == 2)
        let empty = try decoder.decode(Conversation.self, from: Data(#"{"conversationId":"c","messages":[],"activeDraft":null}"#.utf8))
        precondition(empty.activeDraft == nil)
        let future = try decoder.decode(Message.self, from: Data(#"{"messageId":"m","traceId":"t","role":"assistant","kind":"future","text":"Текст сервера","data":[1],"actions":["confirm"]}"#.utf8))
        precondition(future.text == "Текст сервера" && future.allowedActions.isEmpty)
        Swift.print("TL1: decoded", rows.count, "fixtures; nulls, decimal strings and unknown kind passed")
    }
}
