enum Payload: Sendable {
    struct Clarification: Decodable, Sendable {
        struct Candidate: Decodable, Sendable {
            let name: String
            let unp: String
        }

        struct Choice: Sendable {
            let title: String
            let detail: String?
            let reply: String
            let icon: String
        }

        let missing: [String]
        let accounts: [String]?
        let suggestedAccount: String?
        let candidates: [Candidate]?
        let items: [SearchItem]?

        var choices: [Choice] {
            let accountChoices = (accounts ?? []).map { account in
                Choice(title: account,
                       detail: account == suggestedAccount ? "Счёт из исходного платежа" : nil,
                       reply: account, icon: "building.columns")
            }
            let candidateChoices = (candidates ?? []).map { candidate in
                Choice(title: candidate.name, detail: "УНП " + candidate.unp,
                       reply: "УНП " + candidate.unp, icon: "person.crop.circle")
            }
            let documentChoices = (items ?? []).map { item in
                Choice(title: "Документ № \(item.documentId)",
                       detail: "\(item.date) · \(item.amount) \(item.currency)\n\(item.purpose)",
                       reply: "Документ \(item.documentId)", icon: "doc.text")
            }
            return accountChoices + candidateChoices + documentChoices
        }
    }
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
    case user, assistant, unknown, clarification(Clarification), search([SearchItem]), draft(Draft)
    case forecast(Forecast), status(Status), explanation(Explanation), error(Problem), legal(LegalAnswer)
}
