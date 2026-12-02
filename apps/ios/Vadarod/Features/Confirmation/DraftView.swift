import SwiftUI

struct DraftView: View {
    let model: ChatViewModel
    let draftID: String
    @State private var settingsOpen = false
    @Environment(\.theme) var theme

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                FeedbackView(model: model, openSettings: { settingsOpen = true })
                if !model.draftChanges.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Изменения черновика").font(.headline)
                        ForEach(model.draftChanges, id: \.self) { change in
                            Text(change).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .foregroundStyle(theme.text).padding(16).glass()
                }
                if let draft = model.conversation?.activeDraft, draft.draftId == draftID {
                    VStack(spacing: 20) {
                        Label("Черновик платежа", systemImage: "doc.text")
                            .font(.title2.bold()).foregroundStyle(theme.accent)

                        if draft.simulation == true || model.simulation {
                            Label("Банковская симуляция", systemImage: "info.circle")
                                .font(.subheadline).foregroundStyle(theme.textSecondary)
                        }

                        Text(draft.amount + " " + draft.currency)
                            .font(.system(size: 42, weight: .bold, design: .rounded))
                            .foregroundStyle(theme.text)

                        VStack(alignment: .leading, spacing: 14) {
                            field("Получатель", draft.recipientName)
                            field("Назначение", draft.purpose)
                            field("IBAN получателя", draft.recipientAccount)
                            if let unp = draft.recipientUnp { field("УНП получателя", unp) }
                            if let bic = draft.recipientBic { field("БИК получателя", bic) }
                            field("Счёт плательщика", draft.payerAccount)
                            field("Комиссия", draft.commission.map { $0 + " " + draft.currency } ?? "Неизвестна")
                            if let balance = draft.availableBalance {
                                field("Проверенный остаток", balance + " " + draft.currency)
                            }
                            if let document = draft.sourceDocumentId {
                                field("Исходный документ", String(document))
                            }
                            field("ID", draft.draftId)
                            field("Версия", String(draft.version))
                        }
                        .padding(16).glass()

                        decisions(draft)
                    }
                } else {
                    ContentUnavailableView("Черновик закрыт", systemImage: "doc.badge.clock",
                                           description: Text("Вернитесь в диалог для актуального состояния."))
                }
            }.padding(20)
        }
        .scrollIndicators(.hidden)
        .background(theme.bg.ignoresSafeArea())
        .navigationTitle("Черновик").navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $settingsOpen) { SettingsView(model: model) }
    }

    private func field(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.caption).foregroundStyle(theme.textSecondary)
            Text(value).fixedSize(horizontal: false, vertical: true)
                .foregroundStyle(theme.text).textSelection(.enabled)
        }.accessibilityElement(children: .combine)
    }

    @ViewBuilder private func decisions(_ draft: Draft) -> some View {
        let actions = model.conversation?.actions(for: draft) ?? []
        VStack(spacing: 12) {
            if actions.contains("confirm") {
                Button("Подтвердить") { model.decide("confirm", on: draft) }
                    .buttonStyle(PrimaryButton())
            }
            if actions.contains("cancel") {
                Button("Отмена") { model.decide("cancel", on: draft) }
                    .buttonStyle(SecondaryButton())
            }
        }
        .disabled(!model.ready || model.working || model.awaitingPayment)
    }
}