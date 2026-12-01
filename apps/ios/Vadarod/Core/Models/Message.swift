import Foundation

struct Message: Decodable, Identifiable, Sendable {
    let messageId, role, kind, text: String
    let traceId: String?
    let actions: [String]
    let data: TraceValue
    let payload: Payload
    var id: String { messageId }

    var allowedActions: Set<String> {
        guard role == "assistant" else { return [] }
        switch payload {
        case .unknown, .user: return []
        case .draft: return Set(actions)
        default: return Set(actions).intersection(["explain", "retry"])
        }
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
        switch kind {
        case "user_text": payload = .user
        case "clarification": payload = .clarification(try box.decode(Payload.Missing.self, forKey: .data).missing)
        case "search_result": payload = .search(try box.decode(Payload.Results.self, forKey: .data).items)
        case "draft": payload = .draft(try box.decode(Draft.self, forKey: .data))
        case "forecast": payload = .forecast(try box.decode(Forecast.self, forKey: .data))
        case "payment_status": payload = .status(try box.decode(Payload.Status.self, forKey: .data))
        case "explanation": payload = .explanation(try box.decode(Payload.Explanation.self, forKey: .data))
        case "error": payload = .error(try box.decode(Payload.Problem.self, forKey: .data))
        case "legal_answer": payload = .legal(try box.decode(LegalAnswer.self, forKey: .data))
        default: payload = .unknown
        }
    }
}
