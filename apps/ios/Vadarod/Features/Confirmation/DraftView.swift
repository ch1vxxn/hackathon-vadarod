import SwiftUI

struct DraftView: View {
    let model: ChatViewModel
    let draftID: String
    @State private var settingsOpen = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                FeedbackView(model: model, openSettings: { settingsOpen = true })
                if let draft = model.conversation?.activeDraft, draft.draftId == draftID {
                    VStack(spacing: 16) {
                        Label("Черновик платежа", systemImage: "doc.text")
                            .font(.title2.bold()).foregroundStyle(Theme.green)

                        Text(draft.amount + " " + draft.currency)
                            .font(.system(size: 42, weight: .bold, design: .rounded))
                            .foregroundStyle(Theme.text)

                        VStack(alignment: .leading, spacing: 14) {
                            field("Получатель", draft.recipientName)
                            field("Назначение", draft.purpose)
                            field("IBAN получателя", draft.recipientAccount)
                            field("Счёт плательщика", draft.payerAccount)
                            field("Комиссия", draft.commission.map { $0 + " " + draft.currency } ?? "Неизвестна")
                            field("ID черновика", draft.draftId)
                            field("Версия", String(draft.version))
                        }
                        .padding(16)
                        .glass()

                        decisions(draft)
                    }
                } else {
                    ContentUnavailableView("Черновик закрыт", systemImage: "doc.badge.clock",
                                           description: Text("Вернитесь в диалог, чтобы увидеть актуальное состояние."))
                }
            }.padding(20)
        }
        .background(Theme.glassGradient.ignoringSafeArea())
        .navigationTitle("Черновик").navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $settingsOpen) { SettingsView(model: model) }
    }

    private func field(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.caption).foregroundStyle(Theme.textMuted)
            Text(value).fixedSize(horizontal: false, vertical: true)
                .foregroundStyle(Theme.text)
                .textSelection(.enabled)
        }.accessibilityElement(children: .combine)
    }

    @ViewBuilder private func decisions(_ draft: Draft) -> some View {
        let actions = model.conversation?.actions(for: draft) ?? []
        VStack(spacing: 12) {
            if actions.contains("confirm") {
                Button { model.decide("confirm", on: draft) } label: {
                    Label("Подтвердить", systemImage: "checkmark.circle.fill")
                        .frame(maxWidth: .infinity).font(.headline)
                }
                .buttonStyle(.plain)
                .padding(16)
                .background(Capsule().fill(Theme.green))
                .foregroundStyle(.white)
            }
            if actions.contains("cancel") {
                Button { model.decide("cancel", on: draft) } label: {
                    Label("Отмена", systemImage: "xmark.circle")
                        .frame(maxWidth: .infinity).font(.headline)
                }
                .buttonStyle(.plain)
                .padding(16)
                .background(Capsule().fill(Color.white.opacity(0.15)))
                .foregroundStyle(Theme.text)
                .overlay(Capsule().stroke(Theme.glassBorder, lineWidth: 1))
            }
        }
        .disabled(!model.ready)
    }
}