import Foundation

struct Message: Decodable, Identifiable, Sendable {
    let messageId, role, kind, text: String
    let traceId: String?
    let actions: [String]
    let data: TraceValue
    let payload: Payload
    var id: String { messageId }

    var forecast: Forecast? {
        switch payload {
        case let .forecast(forecast): return forecast
        case let .legal(answer): return answer.forecast
        default: return nil
        }
    }

    var allowedActions: Set<String> {
        guard role == "assistant" else { return [] }
        switch payload {
        case .unknown, .user: return []
        case .draft: return Set(actions)
        default: return Set(actions).intersection(["explain", "retry"])
        }
    }

    init(localID: String, text: String, traceId: String? = nil) {
        messageId = localID
        role = "user"
        kind = "user_text"
        self.text = text
        self.traceId = traceId
        actions = []
        data = .object([:])
        payload = .user
    }

    private enum Keys: String, CodingKey { case messageId, traceId, role, kind, text, data, actions }

    init(from decoder: Decoder) throws {
        let box = try decoder.container(keyedBy: Keys.self)
        messageId = try box.decode(String.self, forKey: .messageId)
        role = try box.decode(String.self, forKey: .role)
        traceId = try box.decodeIfPresent(String.self, forKey: .traceId)
        text = try box.decode(String.self, forKey: .text)
        actions = try box.decode([String].self, forKey: .actions)
        kind = try box.decode(String.self, forKey: .kind)
        data = try box.decode(TraceValue.self, forKey: .data)
        payload = (try? Self.decodePayload(kind, from: box)) ?? .unknown
    }

    private static func decodePayload(_ kind: String, from box: KeyedDecodingContainer<Keys>) throws -> Payload {
        switch kind {
        case "user_text": return .user
        case "assistant_text": return .assistant
        case "clarification": return .clarification(try box.decode(Payload.Clarification.self, forKey: .data))
        case "search_result": return .search(try box.decode(Payload.Results.self, forKey: .data).items)
        case "draft": return .draft(try box.decode(Draft.self, forKey: .data))
        case "forecast": return .forecast(try box.decode(Forecast.self, forKey: .data))
        case "payment_status": return .status(try box.decode(Payload.Status.self, forKey: .data))
        case "explanation": return .explanation(try box.decode(Payload.Explanation.self, forKey: .data))
        case "error": return .error(try box.decode(Payload.Problem.self, forKey: .data))
        case "legal_answer": return .legal(try box.decode(LegalAnswer.self, forKey: .data))
        default: return .unknown
        }
    }
}
