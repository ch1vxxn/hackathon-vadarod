struct Conversation: Decodable, Sendable {
    let conversationId: String
    let messages: [Message]
    let activeDraft: Draft?

    func actions(for draft: Draft) -> Set<String> {
        for message in messages.reversed() {
            if case let .draft(card) = message.payload,
               card.draftId == draft.draftId, card.version == draft.version {
                return message.allowedActions
            }
        }
        return []
    }
}
