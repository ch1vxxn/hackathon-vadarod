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
}
