struct Forecast: Decodable, Sendable {
    struct Expense: Decodable, Sendable {
        let date, amount, source: String
        let label: String?
        let estimated: Bool?
    }

    struct Deficit: Decodable, Sendable {
        let date, amount: String
    }

    struct IncomeScenario: Decodable, Sendable {
        let items: [Expense]
        let remaining: String
        let firstDeficit: Deficit?
    }

    let account: String?
    let currency, asOf, until, balance, remaining: String
    let items: [Expense]
    let commission: String?
    let assumptions: [String]?
    let firstDeficit: Deficit?
    let unknownExpenses: [String]?
    let incomeScenario: IncomeScenario?
}
