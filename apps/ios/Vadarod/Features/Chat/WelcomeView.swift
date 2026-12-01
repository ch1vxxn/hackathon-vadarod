import SwiftUI

// MARK: - Home Screen (System-driven Light/Dark, with animations)
struct HomeView: View {
    let model: ChatViewModel
    let openChat: () -> Void
    let newChat: () -> Void
    let openVoice: () -> Void
    let openHistory: () -> Void
    let openProfile: () -> Void

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var type
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var animateOrb = false
    @State private var animateCards = false
    @State private var animateTitle = false

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    private let actions = [
        ("doc.text", "Оплатить счёт"),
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
                }
                .padding(.horizontal, 20)
                .padding(.vertical, 6)
            }
            composerBar
        }
        .background { HomeBackground() }
        .toolbar(.hidden, for: .navigationBar)
        .onAppear(perform: playEntranceAnimations)
        .onChange(of: reduceMotion) { _, _ in playEntranceAnimations() }
    }

    private func playEntranceAnimations() {
        guard !reduceMotion else {
            animateOrb = true
            animateCards = true
            animateTitle = true
            return
        }
        withAnimation(.spring(response: 0.6, dampingFraction: 0.7).delay(0.1)) { animateOrb = true }
        withAnimation(.spring(response: 0.6, dampingFraction: 0.7).delay(0.3)) { animateTitle = true }
        withAnimation(.spring(response: 0.6, dampingFraction: 0.7).delay(0.5)) { animateCards = true }
    }

    // MARK: - Hero
    private var heroSection: some View {
        VStack(spacing: 14) {
            HStack(spacing: 6) {
                Circle().fill(palette.accent).frame(width: 6, height: 6)
                Text("BUBI ASSISTANT")
                    .font(.system(size: 11, weight: .semibold))
                    .tracking(1.5)
                    .foregroundStyle(palette.accent)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .liquidGlass(
                radius: 16,
                tint: palette.glassTint,
                fallback: palette.glassFallback,
                border: palette.glassBorder
            )
            .opacity(animateTitle ? 1 : 0)
            .offset(y: animateTitle ? 0 : 10)

            Button(action: newChat) {
                StartOrbView(diameter: 160)
                    .contentShape(Rectangle())
            }
            .buttonStyle(MascotButtonStyle())
            .disabled(model.working)
            .accessibilityLabel("Новый чат")
            .accessibilityHint("Создаёт новый диалог с BUBI")
            .accessibilityIdentifier("newChat")
            .scaleEffect(animateOrb ? 1 : 0.85)
            .opacity(animateOrb ? 1 : 0)

            VStack(spacing: 2) {
                Text("Чем помочь")
                    .foregroundStyle(palette.text)
                Text("вашему бизнесу?")
                    .foregroundStyle(palette.accent)
            }
            .font(.system(size: 28, weight: .bold, design: .rounded))
            .multilineTextAlignment(.center)
            .lineLimit(1)
            .minimumScaleFactor(0.75)
            .accessibilityElement(children: .combine)
            .opacity(animateTitle ? 1 : 0)

            Text("Платежи, документы и финансы в одном чате с AI")
                .font(.system(size: 13))
                .foregroundStyle(palette.textSecondary)
                .multilineTextAlignment(.center)
                .opacity(animateTitle ? 1 : 0)
        }
        .padding(.top, 12)
        .padding(.bottom, 4)
        .frame(maxWidth: .infinity)
    }

    // MARK: - Quick Actions
    private var quickActionsSection: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Быстрые действия")
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(palette.text)

            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: type.isAccessibilitySize ? 1 : 2),
                spacing: 12
            ) {
                ForEach(Array(actions.enumerated()), id: \.1.1) { index, pair in
                    Button {
                        model.input = pair.1
                        openChat()
                    } label: { quickCard(icon: pair.0, title: pair.1) }
                    .buttonStyle(PressFeedbackStyle())
                    .opacity(animateCards ? 1 : 0)
                    .offset(y: animateCards ? 0 : 20)
                    .animation(
                        reduceMotion ? nil : .spring(response: 0.5, dampingFraction: 0.7)
                            .delay(0.5 + Double(index) * 0.08),
                        value: animateCards
                    )
                }
            }
        }
    }

    private func quickCard(icon: String, title: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top) {
                Image(systemName: icon)
                    .font(.system(size: 18, weight: .medium))
                    .foregroundStyle(palette.accent)
                    .frame(width: 38, height: 38)
                    .background(Circle().fill(palette.accent.opacity(0.16)))
                Spacer()
                Image(systemName: "arrow.up.right")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(palette.accent.opacity(0.72))
            }
            .accessibilityHidden(true)
            Spacer(minLength: 4)
            Text(title)
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(palette.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(14)
        .frame(maxWidth: .infinity, minHeight: 92, alignment: .leading)
        .liquidGlass(
            tint: palette.glassTint,
            fallback: palette.glassFallback,
            border: palette.glassBorder
        )
    }

    // MARK: - Header
    private var header: some View {
        HStack {
            Button(action: openHistory) {
                Image(systemName: "line.3.horizontal")
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(palette.accent)
                    .frame(width: 44, height: 44)
                    .liquidGlass(
                        radius: 14,
                        tint: palette.glassTint,
                        fallback: palette.glassFallback,
                        border: palette.glassBorder,
                        interactive: true
                    )
            }
            .buttonStyle(PressFeedbackStyle())
            .accessibilityLabel("История чатов")
            .accessibilityHint("Открывает список сохранённых диалогов")
            .accessibilityIdentifier("chatHistory")

            Spacer()
            VStack(spacing: 2) {
                Text("BUBI")
                    .font(.system(size: 24, weight: .bold, design: .rounded))
                    .foregroundStyle(palette.text)
                HStack(spacing: 4) {
                    Text("Vadarod").font(.system(size: 12, weight: .medium))
                    Circle().fill(palette.accent).frame(width: 5, height: 5)
                }.foregroundStyle(palette.textSecondary)
            }
            .accessibilityElement(children: .combine)
            Spacer()

            Color.clear
                .frame(width: 44, height: 44)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, 20).padding(.vertical, 10)
    }

    // MARK: - Composer
    private var composerBar: some View {
        HStack(spacing: 10) {
            Button(action: openProfile) {
                Image(systemName: "person")
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(palette.accent)
                    .frame(width: 44, height: 44)
                    .background(Circle().fill(palette.accent.opacity(0.16)))
                    .overlay(Circle().stroke(palette.glassBorder, lineWidth: 1))
            }
            .buttonStyle(PressFeedbackStyle())
            .contentShape(Circle())
            .accessibilityLabel("Профиль")
            .accessibilityHint("Открывает заглушку профиля")
            .accessibilityIdentifier("profile")
            Button(action: openChat) {
                Text("Что нужно сделать?")
                    .lineLimit(1).foregroundStyle(palette.textSecondary)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(PressFeedbackStyle())
            .accessibilityIdentifier("openComposer")

            Button(action: openVoice) {
                Image(systemName: "waveform")
                    .font(.headline)
                    .frame(width: 44, height: 44)
                    .background(Circle().fill(palette.accent.opacity(0.20)))
                    .foregroundStyle(palette.accent)
            }
            .buttonStyle(PressFeedbackStyle())
            .accessibilityLabel("Голосовой ввод")

            Button(action: openChat) {
                Label("Отправить", systemImage: "arrow.up")
                    .labelStyle(.iconOnly)
                    .font(.headline)
                    .frame(width: 44, height: 44)
                    .foregroundStyle(palette.onAccent)
                    .background(Circle().fill(palette.accent))
            }
            .buttonStyle(PressFeedbackStyle())
            .accessibilityIdentifier("openComposer")
        }
        .padding(.leading, 8).padding(.trailing, 8)
        .frame(height: 58)
        .liquidGlass(
            radius: 24,
            tint: palette.glassTint,
            fallback: palette.glassFallback,
            border: palette.glassBorder
        )
        .padding(.horizontal, 20).padding(.vertical, 8)
    }
}
