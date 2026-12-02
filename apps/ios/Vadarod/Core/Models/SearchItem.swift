struct SearchItem: Decodable, Sendable {
    let documentId: Int
    let date, amount, currency, purpose, status: String
}

/// B9's bank document list entry. Unknown document attributes are preserved.
struct BankDocument: Decodable, Identifiable, Sendable {
    struct Status: Decodable, Sendable {
        let name: String
        let businessDescription: String?
    }

    struct Attribute: Decodable, Sendable {
        let enumName: String
        let value: String?
    }

    let id: Int
    let docType: String
    let status: Status
    let attributes: [Attribute]

    var counterparty: String? { field("COMMON_COLUMNS_CONTRAGENT") }
    var purpose: String? { field("PAYMENT_PURPOSE") }
    var date: String? { field("COMMON_COLUMNS_DOC_DATE") }
    var payer: String? { field("COMMON_COLUMNS_CUSTOMER_ACCOUNT") }
    var recipient: String? { field("COMMON_COLUMNS_CONTRAGENT_ACCOUNT") }
    var amount: String? {
        guard let amount = field("COMMON_COLUMNS_AMOUNT") else { return nil }
        let code = field("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE")
        let currencies = ["933": "BYN", "643": "RUB", "840": "USD", "978": "EUR"]
        guard let code else { return amount }
        return amount + " " + (currencies[code] ?? code)
    }

    private func field(_ key: String) -> String? {
        guard let value = attributes.first(where: { $0.enumName == key })?.value,
              !value.isEmpty else { return nil }
        return value
    }
}
