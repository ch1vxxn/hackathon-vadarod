struct SearchItem: Decodable, Sendable {
    let documentId: Int
    let date, amount, currency, purpose, status: String
}
