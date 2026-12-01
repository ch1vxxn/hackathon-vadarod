enum Payload: Sendable {
    struct Missing: Decodable { let missing: [String] }
    struct Results: Decodable { let items: [SearchItem] }
    struct Status: Decodable, Sendable {
        let draftId, status: String
        let documentId: Int?
        let version: Int?
    }
    struct Explanation: Decodable, Sendable { let steps, sources, assumptions: [String] }
    struct Problem: Decodable, Sendable {
        let code: String
        let currentDraft: Draft?
    }
    case user, assistant, unknown, clarification([String]), search([SearchItem]), draft(Draft)
    case forecast(Forecast), status(Status), explanation(Explanation), error(Problem), legal(LegalAnswer)
}
