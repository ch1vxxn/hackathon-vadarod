import SwiftUI

struct ChatHistoryView: View {
    let model: ChatViewModel
    let openSession: (String) -> Void
    let openHome: () -> Void
    let openSettings: () -> Void
    let openDocuments: () -> Void
    let openProfile: () -> Void
    let close: () -> Void

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage("bubi.history.expanded") private var showsChats = true

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 8) {
                header
                menu("Главная", "house", "workspaceHome", selected: true, action: openHome)
                menu("Документы", "doc.on.doc", "workspaceDocuments", action: openDocuments)
                if DemoSettings.allowsConnectionEditing {
                    menu("Настройки", "gearshape", "workspaceSettings", action: openSettings)
                }
                menu("Диалоги", "bubble.left.and.bubble.right", "workspaceChats", expanded: showsChats) {
                    withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.18)) {
                        showsChats.toggle()
                    }
                }
                if showsChats { chats }
            }
            .padding(.horizontal, 20).padding(.top, 12).padding(.bottom, 20)
        }
        .scrollIndicators(.hidden)
        .safeAreaInset(edge: .bottom) {
            menu("Профиль", "person.crop.circle", "profile", action: openProfile)
                .padding().background(palette.backgroundTop)
        }
        .background { HomeBackground() }
    }

    // MARK: - Header
    private var header: some View {
        HStack(spacing: 10) {
            StartOrbView(diameter: 24, animated: false)
                .frame(width: 42, height: 42)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text("BUBI").font(.headline).foregroundStyle(palette.text)
                Text("Бизнес-ассистент").font(.caption).foregroundStyle(palette.textSecondary)
            }
            Spacer(minLength: 0)
            if DemoSettings.allowsConnectionEditing {
                Button(action: openSettings) {
                    EmeraldIcon(symbol: "gearshape")
                        .emeraldSurface(Circle(), material: .ultraThinMaterial)
                }
                .accessibilityLabel("Настройки")
                .accessibilityIdentifier("settings")
            }
            Button(action: close) {
                EmeraldIcon(symbol: "xmark")
                    .emeraldSurface(Circle(), material: .ultraThinMaterial)
            }
            .accessibilityLabel("Закрыть историю")
        }
        .buttonStyle(.plain)
        .padding(.bottom, 6)
    }

    // MARK: - Chats
    @ViewBuilder private var chats: some View {
        if model.sessions.isEmpty {
            Text("История пока пуста. Создайте диалог кнопкой «+» в чате.")
                .font(.subheadline)
                .foregroundStyle(palette.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 12).padding(.vertical, 8)
        } else {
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
    }

    private func menu(_ title: String, _ icon: String, _ id: String,
                      selected: Bool = false, expanded: Bool? = nil, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack {
                Label(title, systemImage: icon)
                Spacer(minLength: 0)
                if let expanded {
                    Image(systemName: expanded ? "chevron.down" : "chevron.right")
                        .font(.caption.weight(.semibold))
                        .accessibilityHidden(true)
                }
            }
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .foregroundStyle(palette.accent)
            .padding(.horizontal, 12)
            .background(palette.accent.opacity(selected ? 0.14 : 0),
                        in: RoundedRectangle(cornerRadius: 16))
            .emeraldSurface(RoundedRectangle(cornerRadius: 16))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
        .accessibilityValue(expanded.map { $0 ? "Развёрнуто" : "Свёрнуто" } ?? "")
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
