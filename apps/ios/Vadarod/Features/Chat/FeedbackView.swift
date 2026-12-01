import SwiftUI

struct FeedbackView: View {
    let model: ChatViewModel
    let openSettings: () -> Void

    var body: some View {
        VStack(spacing: 6) {
            if model.offline {
                Label(APIError.offline.notice, systemImage: "wifi.slash")
                    .font(.subheadline).padding(8).foregroundStyle(Theme.textMuted)
                    .frame(maxWidth: .infinity)
                    .glass()
            }
            switch model.state {
            case .setup:
                Button("Подключить демо-сессию", action: openSettings)
                    .font(.subheadline).tint(Theme.green)
            case .loading:
                ProgressView("Обновление диалога…").font(.caption).tint(Theme.green)
            case let .failed(text):
                if !model.offline || text != APIError.offline.notice {
                    Text(text).font(.subheadline).foregroundStyle(Theme.textMuted)
                }
                HStack {
                    Button("Повторить", action: model.retry).disabled(model.offline).tint(Theme.green)
                    Button("Настройки", action: openSettings).tint(Theme.green)
                }
            case .content, .empty:
                if model.hasPendingMessage {
                    Button("Повторить отправку", action: model.retry).disabled(model.offline).tint(Theme.green)
                }
            }
            if let notice = model.notice {
                Text(notice).font(.subheadline).foregroundStyle(Theme.green)
            }
        }
        .multilineTextAlignment(.center)
        .padding(.horizontal, 20)
    }
}