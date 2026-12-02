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
                if let draft = model.conversation?.activeDraft, draft.draftId == draftID {
                    VStack(spacing: 20) {
                        Label("Черновик платежа", systemImage: "doc.text")
                            .font(.title2.bold()).foregroundStyle(theme.accent)
                        Text("Симуляция").font(.caption).foregroundStyle(theme.textSecondary)

                        Text(draft.amount + " " + draft.currency)
                            .font(.system(size: 42, weight: .bold, design: .rounded))
                            .foregroundStyle(theme.text)

                        VStack(alignment: .leading, spacing: 14) {
                            field("Получатель", draft.recipientName)
                            field("Назначение", draft.purpose)
                            field("IBAN получателя", draft.recipientAccount)
                            field("Счёт плательщика", draft.payerAccount)
                            field("Комиссия", draft.commission.map { $0 + " " + draft.currency } ?? "Неизвестна")
                            field("ID", draft.draftId)
                            field("Версия", String(draft.version))
                        }
                        .padding(16).glass()

                        decisions(draft).id("\(draft.draftId):\(draft.version)")
                    }
                } else {
                    ContentUnavailableView("Черновик закрыт", systemImage: "doc.badge.clock",
                                           description: Text("Вернитесь в диалог для актуального состояния."))
                }
            }.padding(20)
        }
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
                SmsConfirmationView(model: model, draft: draft)
            }
            if actions.contains("cancel") {
                Button("Отмена") { model.decide("cancel", on: draft) }
                    .buttonStyle(SecondaryButton())
            }
        }
        .disabled(!model.ready)
    }
}


private struct SmsConfirmationView: View {
    let model: ChatViewModel
    let draft: Draft
    @State private var challenge: APIClient.SmsChallenge?
    @State private var code = ""
    @State private var notice: String?
    @State private var sending = false

    var body: some View {
        VStack(spacing: 10) {
            if let challenge {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    let expired = context.date >= challenge.date(challenge.expiresAt)
                    Text("Код на номер \(challenge.maskedPhone)")
                    TextField("Код из SMS", text: $code)
                        .keyboardType(.numberPad)
                        .textContentType(.oneTimeCode)
                        .textFieldStyle(.roundedBorder)
                        .disabled(expired || model.working || sending)
                    if challenge.demo {
                        Text("Тестовое SMS доступно в терминале сервера через sms-inbox.")
                            .font(.caption)
                    }
                    if expired { Text("Код истёк. Запросите новый.").font(.caption) }
                    Button("Подтвердить платёж") {
                        model.decide("confirm", on: draft, challengeId: challenge.challengeId, code: code)
                        code = ""
                    }
                    .buttonStyle(PrimaryButton())
                    .disabled(expired || model.working || sending ||
                              code.range(of: "^[0-9]{6}$", options: .regularExpression) == nil)
                    Button("Отправить снова") { send() }
                        .buttonStyle(SecondaryButton())
                        .disabled(context.date < challenge.date(challenge.resendAt) || model.working || sending)
                }
            } else {
                Button("Подтвердить по SMS") { send() }
                    .buttonStyle(PrimaryButton())
                    .disabled(model.working || sending)
            }
            if let notice { Text(notice).font(.caption) }
        }
    }

    private func send() {
        sending = true
        notice = nil
        Task {
            defer { sending = false }
            do {
                challenge = try await model.requestSms(for: draft)
                code = ""
            } catch let error as APIError {
                notice = error.notice
            } catch {
                notice = "Не удалось отправить SMS."
            }
        }
    }
}
