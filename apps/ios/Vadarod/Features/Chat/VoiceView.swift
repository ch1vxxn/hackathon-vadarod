import SwiftUI

struct VoiceView: View {
    let openComposer: () -> Void
    @Environment(\.dismiss) private var dismiss
    @Environment(\.theme) private var theme

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    StartOrbView(diameter: 112)
                    Text("Голосовой ввод")
                        .font(.title2.bold())
                        .foregroundStyle(theme.text)
                    Text("Откройте чат и нажмите микрофон на клавиатуре iPhone, чтобы продиктовать сообщение. Перед отправкой можно проверить текст.")
                        .font(.body)
                        .multilineTextAlignment(.center)
                        .foregroundStyle(theme.textSecondary)
                    Button("Открыть чат", action: openComposer)
                        .buttonStyle(PrimaryButton())
                }
                .frame(maxWidth: 360)
                .padding(24)
                .frame(maxWidth: .infinity)
            }
            .background(theme.bg.ignoresSafeArea())
            .toolbar { Button("Закрыть") { dismiss() }.foregroundStyle(theme.accent) }
        }
    }
}
