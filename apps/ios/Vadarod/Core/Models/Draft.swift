struct Draft: Decodable, Equatable, Sendable {
    let draftId: String
    let version: Int
    let amount, currency, payerAccount, recipientName, recipientAccount, purpose: String
    let recipientUnp, recipientBic: String?
    let simulation: Bool?
    let commission: String?
    let availableBalance: String?
    let sourceDocumentId: Int?
    let status: String?

    func changes(from previous: Draft) -> [String] {
        let fields: [(String, String?, String?)] = [
            ("ID", previous.draftId, draftId),
            ("Версия", String(previous.version), String(version)),
            ("Сумма", previous.amount + " " + previous.currency, amount + " " + currency),
            ("Получатель", previous.recipientName, recipientName),
            ("Назначение", previous.purpose, purpose),
            ("IBAN получателя", previous.recipientAccount, recipientAccount),
            ("УНП получателя", previous.recipientUnp, recipientUnp),
            ("БИК получателя", previous.recipientBic, recipientBic),
            ("Счёт плательщика", previous.payerAccount, payerAccount),
            ("Комиссия", previous.commission, commission),
            ("Доступный остаток", previous.availableBalance, availableBalance),
            ("Исходный документ", previous.sourceDocumentId.map(String.init), sourceDocumentId.map(String.init)),
            ("Статус", previous.status, status)
        ]
        return fields.compactMap { name, old, new in
            guard old != new else { return nil }
            return name + ": " + (old ?? "—") + " → " + (new ?? "—")
        }
    }
}
