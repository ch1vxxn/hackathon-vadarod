import SwiftUI

struct ChatHistoryView: View {
    let model: ChatViewModel
    let openSession: (String) -> Void
    let openSettings: () -> Void
    let close: () -> Void

    @Environment(\.colorScheme) private var colorScheme

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        ScrollView {
            if model.sessions.isEmpty {
                emptyState
                    .padding(.horizontal, 24)
                    .padding(.top, 80)
            } else {
                LazyVStack(spacing: 12) {
                    ForEach(model.sessions) { session in
                        Button { openSession(session.id) } label: {
                            ChatSessionRow(session: session)
                        }
                        .buttonStyle(PressFeedbackStyle())
                        .disabled(model.working)
                        .accessibilityHint("Открывает сохранённый диалог")
                        .liquidGlass(
                            tint: palette.glassTint,
                            fallback: palette.glassFallback,
                            border: palette.glassBorder
                        )
                    }
                }
                .padding(.horizontal, 20)
                .padding(.top, 12)
                .padding(.bottom, 24)
            }
        }
        .background { HomeBackground() }
        .navigationTitle("История чатов")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarBackground(palette.backgroundTop, for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                Button(action: close) {
                    Image(systemName: "chevron.left")
                        .frame(minWidth: 44, minHeight: 44)
                }
                .buttonStyle(PressFeedbackStyle())
                .accessibilityLabel("Закрыть историю")
            }
            ToolbarItem(placement: .topBarTrailing) {
                Button(action: openSettings) {
                    Image(systemName: "gearshape")
                        .font(.system(size: 17, weight: .semibold))
                        .foregroundStyle(palette.accent)
                        .frame(width: 44, height: 44)
                }
                .buttonStyle(PressFeedbackStyle())
                .accessibilityLabel("Настройки демо")
                .accessibilityIdentifier("settings")
            }
        }
    }

    private var emptyState: some View {
        VStack(spacing: 16) {
            Image(systemName: "bubble.left.and.bubble.right")
                .font(.system(size: 30, weight: .medium))
                .foregroundStyle(palette.accent)
                .frame(width: 72, height: 72)
                .background(Circle().fill(palette.accent.opacity(0.14)))
                .accessibilityHidden(true)

            Text("История пока пуста")
                .font(.title3.weight(.semibold))
                .foregroundStyle(palette.text)

            Text("Диалоги появятся здесь после первого сообщения.")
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
        .accessibilityElement(children: .combine)
    }
}

struct ChatSessionRow: View {
    let session: ChatSession

    @Environment(\.colorScheme) private var colorScheme

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "bubble.left.and.bubble.right")
                .foregroundStyle(palette.accent)
                .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 4) {
                Text(session.title)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(palette.text)
                    .lineLimit(2)
                Text(session.updatedAt.formatted(date: .abbreviated, time: .shortened))
                    .font(.caption)
                    .foregroundStyle(palette.textSecondary)
            }

            Spacer(minLength: 8)

            Image(systemName: "chevron.right")
                .font(.caption.weight(.semibold))
                .foregroundStyle(palette.accent)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .frame(minHeight: 56)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}
