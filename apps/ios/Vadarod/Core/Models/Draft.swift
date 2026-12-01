struct Draft: Decodable, Equatable, Sendable {
    let draftId: String
    let version: Int
    let amount, currency, payerAccount, recipientName, recipientAccount, purpose: String
    let commission: String?
    let availableBalance: String?
    let sourceDocumentId: Int?
    let status: String?
}
