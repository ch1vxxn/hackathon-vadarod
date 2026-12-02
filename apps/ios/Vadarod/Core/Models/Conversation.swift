struct Conversation: Decodable, Sendable {
    let conversationId: String
    let messages: [Message]
    let activeDraft: Draft?

    func actions(for draft: Draft) -> Set<String> {
        for message in messages.reversed() {
            if case let .draft(card) = message.payload, card == draft { return message.allowedActions }
        }
        return []
    }
}
