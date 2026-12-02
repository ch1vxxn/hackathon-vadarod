import SwiftUI

struct ProfileView: View {
    let model: ChatViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        NavigationStack {
            VStack {
                Spacer()

                VStack(spacing: 18) {
                    Image(systemName: "person")
                        .font(.system(size: 32, weight: .medium))
                        .foregroundStyle(palette.accent)
                        .frame(width: 80, height: 80)
                        .background(Circle().fill(palette.accent.opacity(0.14)))
                        .overlay(Circle().stroke(palette.glassBorder, lineWidth: 1))
                        .accessibilityHidden(true)

                    Text("Демо-сессия BUBI")
                        .font(.title3.weight(.semibold))
                        .foregroundStyle(palette.text)
                        .multilineTextAlignment(.center)

                    Text(model.settings.url?.host ?? "Сервер не настроен")
                    Text(model.conversation.map { "Диалог · " + $0.conversationId } ?? "Диалог не загружен")
                        .font(.subheadline)
                        .foregroundStyle(palette.textSecondary)
                        .multilineTextAlignment(.center)
                }
                .padding(28)
                .frame(maxWidth: .infinity)
                .liquidGlass(
                    radius: 24,
                    tint: palette.glassTint,
                    fallback: palette.glassFallback,
                    border: palette.glassBorder
                )
                .padding(.horizontal, 24)

                Spacer()
            }
            .background { HomeBackground() }
            .navigationTitle("Профиль")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarBackground(palette.backgroundTop, for: .navigationBar)
            .toolbarColorScheme(colorScheme, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Закрыть") { dismiss() }
                        .foregroundStyle(palette.accent)
                        .frame(minWidth: 44, minHeight: 44)
                }
            }
        }
        .presentationDetents([.medium])
        .presentationDragIndicator(.visible)
    }
}
