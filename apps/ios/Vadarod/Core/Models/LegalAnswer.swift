struct LegalAnswer: Decodable, Sendable {
    struct Claim: Decodable, Sendable {
        let text: String
        let sourceIds: [String]
    }
    struct Citation: Decodable, Sendable {
        let id, title, locator, url, type, asOf, excerpt: String
    }
    let status, asOf: String
    let claims: [Claim]
    let citations: [Citation]
    let forecast: Forecast?

    var statusTitle: String {
        switch status {
        case "supported": "Подтверждено источниками"
        case "needs_context": "Нужно уточнение"
        case "insufficient_sources": "Недостаточно источников"
        default: "Правовая справка"
        }
    }

    var needsClarification: Bool {
        status == "needs_context" || status == "insufficient_sources"
    }
}
