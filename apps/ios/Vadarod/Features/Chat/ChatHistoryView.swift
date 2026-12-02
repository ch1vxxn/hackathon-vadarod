import SwiftUI

struct ChatHistoryView: View {
    let model: ChatViewModel
    let openSession: (String) -> Void
    let openSettings: () -> Void
    let openAnalytics: () -> Void
    let openDocuments: () -> Void
    let openProfile: () -> Void
    let close: () -> Void

    @Environment(\.colorScheme) private var colorScheme

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                menu("Аналитика", "chart.xyaxis.line", "workspaceAnalytics", openAnalytics)
                menu("Документы", "doc.on.doc", "workspaceDocuments", openDocuments)
                menu("Настройки", "gearshape", "workspaceSettings", openSettings)
                Text("Чаты").font(.headline).foregroundStyle(palette.text)
            }
            .padding(.horizontal, 20).padding(.top, 12)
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
        .safeAreaInset(edge: .bottom) {
            menu("Профиль", "person.crop.circle", "profile", openProfile)
                .padding().background(palette.backgroundTop)
        }
        .background { HomeBackground() }
        .safeAreaInset(edge: .top, spacing: 0) {
            HStack(spacing: 4) {
                Button(action: close) {
                    EmeraldIcon(symbol: "chevron.left")
                        .emeraldSurface(Circle(), material: .ultraThinMaterial)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Закрыть историю")
                Spacer(minLength: 0)
                Text("История чатов")
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 0)
                Button(action: openSettings) {
                    EmeraldIcon(symbol: "gearshape")
                        .emeraldSurface(Circle(), material: .ultraThinMaterial)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Настройки демо")
                .accessibilityIdentifier("settings")
            }
            .foregroundStyle(palette.text)
            .padding(.horizontal, 12).padding(.bottom, 6)
            .background(palette.backgroundTop)
        }
    }

    private func menu(_ title: String, _ icon: String, _ id: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: icon)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .foregroundStyle(palette.accent)
                .padding(.horizontal, 12)
                .emeraldSurface(RoundedRectangle(cornerRadius: 16))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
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
