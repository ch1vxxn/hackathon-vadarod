import SwiftUI

struct FeedbackView: View {
    let model: ChatViewModel
    let openSettings: () -> Void
    var showsSendingStatus = true
    @Environment(\.theme) var theme

    var body: some View {
        VStack(spacing: 6) {
            if model.offline {
                Label(APIError.offline.notice, systemImage: "wifi.slash")
                    .font(.subheadline).padding(8).foregroundStyle(theme.textSecondary)
                    .frame(maxWidth: .infinity).glass()
            }
            switch model.state {
            case .idle:
                if DemoSettings.allowsConnectionEditing {
                    Button("Подключить демо-сессию", action: openSettings)
                        .font(.subheadline).tint(theme.accent)
                } else {
                    Text("Подключение пока недоступно.")
                        .font(.subheadline).foregroundStyle(theme.textSecondary)
                }
            case .loading:
                ProgressView("Обновление диалога…").font(.caption).tint(theme.accent)
            case .sending:
                if showsSendingStatus {
                    ProgressView("Буби готовит ответ…").font(.caption).tint(theme.accent)
                }
            case .processing:
                ProgressView("Проверяем решение по черновику…").font(.caption).tint(theme.accent)
            case let .failed(text):
                if !model.offline || text != APIError.offline.notice {
                    Text(text).font(.subheadline).foregroundStyle(theme.textSecondary)
                }
                HStack {
                    Button("Повторить", action: model.retry).disabled(model.offline).tint(theme.accent)
                    if DemoSettings.allowsConnectionEditing {
                        Button("Настройки", action: openSettings).tint(theme.accent)
                    }
                }
            case .loaded, .success:
                if model.hasPendingMessage && !model.awaitingPayment {
                    Button("Повторить отправку", action: model.retry).disabled(model.offline).tint(theme.accent)
                }
            }
            if model.historyNeedsRefresh && !model.working {
                Button("Обновить историю", action: model.refresh).disabled(model.offline).tint(theme.accent)
            }
            if model.awaitingPayment && !model.hasQueuedNewChat {
                Text("Ожидаем сверки статуса платежа").font(.subheadline)
                Button("Сверить платёж", action: model.reconcilePayment)
                    .disabled(model.offline || model.working).tint(theme.accent)
            }
            if let notice = model.notice {
                Text(notice).font(.subheadline).foregroundStyle(theme.accent)
            }
        }
        .multilineTextAlignment(.center).padding(.horizontal, 20)
    }
}