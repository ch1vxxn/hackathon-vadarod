struct Forecast: Decodable, Sendable {
    struct Expense: Decodable, Sendable { let date, amount, source: String }
    let account, currency, asOf, until, balance, remaining: String
    let items: [Expense]
    let commission: String?
}
