import SwiftUI

// MARK: - Home Screen (System-driven Light/Dark, with animations)
struct HomeView: View {
    let model: ChatViewModel
    let openChat: () -> Void
    let newChat: () -> Void
    let openSession: (String) -> Void
    let openVoice: () -> Void
    let openSettings: () -> Void
    @Environment(\.theme) var theme
    @Environment(\.dynamicTypeSize) private var type
    @State private var animateOrb = false
    @State private var animateCards = false
    @State private var animateTitle = false

    private let actions = [
        ("document.text", "Оплатить счёт"),
        ("building.columns", "Уплатить налоги"),
        ("person.2", "Выплатить зарплату"),
        ("arrow.left.arrow.right", "Перевести себе")
    ]

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(spacing: 20) {
                    heroSection
                    quickActionsSection
                    if !model.sessions.isEmpty { historySection }
                }
                .padding(.horizontal, 20)
                .padding(.vertical, 6)
            }
            composerBar
        }
        .background(theme.bg.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
        .onAppear {
            withAnimation(.spring(response: 0.6, dampingFraction: 0.7).delay(0.1)) { animateOrb = true }
            withAnimation(.spring(response: 0.6, dampingFraction: 0.7).delay(0.3)) { animateTitle = true }
            withAnimation(.spring(response: 0.6, dampingFraction: 0.7).delay(0.5)) { animateCards = true }
        }
    }

    // MARK: - Hero
    private var heroSection: some View {
        VStack(spacing: 14) {
            // Badge
            HStack(spacing: 6) {
                Circle().fill(theme.accent).frame(width: 6, height: 6)
                Text("BUBI ASSISTANT")
                    .font(.system(size: 10, weight: .semibold))
                    .tracking(1.5)
                    .foregroundStyle(theme.accent)
            }
            .opacity(animateTitle ? 1 : 0)
            .offset(y: animateTitle ? 0 : 10)

            // Orb
            Button(action: newChat) {
                OrbView(diameter: 160, usesHeroStyle: true)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Новый чат")
            .scaleEffect(animateOrb ? 1 : 0.85)
            .opacity(animateOrb ? 1 : 0)
            .shadow(color: theme.accentGlow, radius: animateOrb ? 30 : 0, y: 10)

            // Title
            VStack(spacing: 2) {
                Text("Чем помочь")
                    .foregroundStyle(theme.text)
                Text("вашему бизнесу?")
                    .foregroundStyle(theme.accent)
            }
            .font(.system(size: 28, weight: .bold, design: .rounded))
            .multilineTextAlignment(.center)
            .lineLimit(1)
            .minimumScaleFactor(0.75)
            .opacity(animateTitle ? 1 : 0)

            Text("Платежи, документы и финансы в одном чате с AI")
                .font(.system(size: 13))
                .foregroundStyle(theme.textSecondary)
                .multilineTextAlignment(.center)
                .opacity(animateTitle ? 1 : 0)
        }
        .padding(24)
        .frame(maxWidth: .infinity)
        .glass()
    }

    // MARK: - Quick Actions
    private var quickActionsSection: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Быстрые действия")
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(theme.text)

            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: type.isAccessibilitySize ? 1 : 2),
                spacing: 12
            ) {
                ForEach(Array(actions.enumerated()), id: \.1.1) { index, pair in
                    Button {
                        withAnimation(.spring(response: 0.3)) {
                            model.input = pair.1
                            openChat()
                        }
                    } label: { quickCard(icon: pair.0, title: pair.1) }
                    .buttonStyle(.plain)
                    .opacity(animateCards ? 1 : 0)
                    .offset(y: animateCards ? 0 : 20)
                    .animation(.spring(response: 0.5, dampingFraction: 0.7).delay(0.5 + Double(index) * 0.08), value: animateCards)
                }
            }
        }
    }

    private func quickCard(icon: String, title: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top) {
                Image(systemName: icon)
                    .font(.system(size: 18, weight: .medium))
                    .foregroundStyle(theme.accent)
                    .frame(width: 38, height: 38)
                    .background(Circle().fill(theme.accentSoft))
                Spacer()
                Image(systemName: "arrow.up.right")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(theme.accent.opacity(0.5))
            }
            Spacer(minLength: 4)
            Text(title)
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(theme.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(14)
        .frame(maxWidth: .infinity, minHeight: 92, alignment: .leading)
        .glass()
    }

    // MARK: - History
    private var historySection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("История чатов")
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(theme.text)
            VStack(spacing: 0) {
                ForEach(model.sessions.prefix(5)) { session in
                    Button { openSession(session.id) } label: { historyRow(session) }
                        .buttonStyle(.plain)
                }
            }
            .glass()
        }
    }

    private func historyRow(_ session: ChatSession) -> some View {
        HStack(spacing: 12) {
            Image(systemName: "bubble.left.and.bubble.right")
                .foregroundStyle(theme.accent)
            Text(session.title).font(.subheadline).foregroundStyle(theme.text).lineLimit(1)
            Spacer()
            Text(session.updatedAt.formatted(date: .abbreviated, time: .shortened))
                .font(.caption).foregroundStyle(theme.textSecondary)
            Image(systemName: "chevron.right")
                .font(.caption.weight(.semibold)).foregroundStyle(theme.accent)
        }
        .padding(.horizontal, 14).frame(minHeight: 44).contentShape(Rectangle())
    }

    // MARK: - Header
    private var header: some View {
        HStack {
            Button(action: openSettings) {
                Image(systemName: "line.3.horizontal")
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(theme.accent)
                    .frame(width: 42, height: 42)
                    .glass(radius: 12)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Настройки")

            Spacer()
            VStack(spacing: 2) {
                Text("BUBI")
                    .font(.system(size: 24, weight: .bold, design: .rounded))
                    .foregroundStyle(theme.text)
                HStack(spacing: 4) {
                    Text("Vadarod").font(.system(size: 12, weight: .medium))
                    Circle().fill(theme.accent).frame(width: 5, height: 5)
                }.foregroundStyle(theme.accent)
            }
            Spacer()

            Button(action: openVoice) {
                Image(systemName: "mic.fill")
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(theme.accent)
                    .frame(width: 42, height: 42)
                    .glass(radius: 12)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Голосовой ввод")
        }
        .padding(.horizontal, 20).padding(.vertical, 10)
    }

    // MARK: - Composer
    private var composerBar: some View {
        HStack(spacing: 10) {
            Image(systemName: "paperclip")
                .font(.system(size: 18, weight: .medium))
                .foregroundStyle(theme.accent.opacity(0.7))
            Button(action: openChat) {
                Text("Что нужно сделать?")
                    .lineLimit(1).foregroundStyle(theme.textTertiary)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("openComposer")

            Button(action: openVoice) {
                Image(systemName: "waveform")
                    .font(.headline)
            }
            .buttonStyle(.plain)
            .frame(width: 44, height: 44)
            .background(Circle().fill(theme.accentSoft))
            .foregroundStyle(theme.accent)

            Button("Отправить", systemImage: "arrow.up", action: openChat)
                .labelStyle(.iconOnly).font(.headline)
                .frame(width: 44, height: 44)
                .foregroundStyle(theme.textInverse)
                .background(Circle().fill(theme.accent))
                .accessibilityIdentifier("openComposer")
        }
        .padding(.leading, 16).padding(.trailing, 8)
        .frame(height: 58)
        .glass()
        .padding(.horizontal, 20).padding(.vertical, 8)
    }
}