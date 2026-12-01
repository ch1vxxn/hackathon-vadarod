import SwiftUI

// MARK: - BUBI Design System (System-driven Light/Dark, iOS 26+)
enum Theme {
    // MARK: Semantic colors — adapt to colorScheme automatically
    struct Palette {
        // Backgrounds
        let bg: Color
        let surface: Color
        let surfaceSecondary: Color
        let glass: Color
        let glassBorder: Color

        // Brand
        let accent: Color
        let accentSoft: Color
        let accentGlow: Color

        // Text
        let text: Color
        let textSecondary: Color
        let textTertiary: Color
        let textInverse: Color

        // Utility
        let shadow: Color
        let divider: Color
        let error: Color
        let success: Color
    }

    static func palette(for scheme: ColorScheme) -> Palette {
        switch scheme {
        case .dark: return darkPalette
        default: return lightPalette
        }
    }

    // MARK: - Start screen palette
    struct HomePalette {
        let backgroundTop: Color
        let backgroundBottom: Color
        let text: Color
        let textSecondary: Color
        let accent: Color
        let onAccent: Color
        let orbGlow: Color
        let ring: Color
        let glassTint: Color
        let glassFallback: Color
        let glassBorder: Color
    }

    static func homePalette(for scheme: ColorScheme) -> HomePalette {
        switch scheme {
        case .dark: return darkHomePalette
        default: return lightHomePalette
        }
    }

    private static let lightHomePalette = HomePalette(
        backgroundTop: Color(red: 247/255, green: 253/255, blue: 249/255),
        backgroundBottom: Color(red: 219/255, green: 245/255, blue: 230/255),
        text: Color(red: 19/255, green: 48/255, blue: 36/255),
        textSecondary: Color(red: 56/255, green: 85/255, blue: 72/255),
        accent: Color(red: 7/255, green: 98/255, blue: 62/255),
        onAccent: .white,
        orbGlow: Color(red: 62/255, green: 224/255, blue: 139/255),
        ring: Color(red: 30/255, green: 129/255, blue: 85/255),
        glassTint: Color(red: 174/255, green: 229/255, blue: 198/255).opacity(0.38),
        glassFallback: Color(red: 239/255, green: 250/255, blue: 244/255),
        glassBorder: Color(red: 44/255, green: 129/255, blue: 92/255).opacity(0.28)
    )

    private static let darkHomePalette = HomePalette(
        backgroundTop: Color(red: 2/255, green: 25/255, blue: 18/255),
        backgroundBottom: Color(red: 4/255, green: 70/255, blue: 45/255),
        text: .white,
        textSecondary: Color.white.opacity(0.84),
        accent: Color(red: 137/255, green: 237/255, blue: 185/255),
        onAccent: Color(red: 3/255, green: 37/255, blue: 24/255),
        orbGlow: Color(red: 42/255, green: 196/255, blue: 120/255),
        ring: Color(red: 116/255, green: 224/255, blue: 170/255),
        glassTint: Color(red: 25/255, green: 111/255, blue: 74/255).opacity(0.32),
        glassFallback: Color(red: 6/255, green: 60/255, blue: 40/255),
        glassBorder: Color.white.opacity(0.20)
    )

    // MARK: Light (Banking Emerald)
    private static let lightPalette = Palette(
        bg: Color(red: 246/255, green: 250/255, blue: 248/255),       // #F6FAF8
        surface: .white,
        surfaceSecondary: Color(red: 237/255, green: 247/255, blue: 242/255), // #EDF7F2
        glass: Color.white.opacity(0.7),
        glassBorder: Color(red: 210/255, green: 230/255, blue: 220/255).opacity(0.6),
        accent: Color(red: 8/255, green: 102/255, blue: 68/255),      // #086644
        accentSoft: Color(red: 225/255, green: 243/255, blue: 232/255), // #E1F3E8
        accentGlow: Color(red: 8/255, green: 102/255, blue: 68/255).opacity(0.12),
        text: Color(red: 20/255, green: 41/255, blue: 33/255),        // #142921
        textSecondary: Color(red: 84/255, green: 106/255, blue: 96/255), // #546A60
        textTertiary: Color(red: 84/255, green: 106/255, blue: 96/255).opacity(0.55),
        textInverse: .white,
        shadow: Color(red: 33/255, green: 74/255, blue: 49/255).opacity(0.08),
        divider: Color(red: 220/255, green: 235/255, blue: 223/255),  // #DCEBDF
        error: Color(red: 200/255, green: 50/255, blue: 50/255),
        success: Color(red: 8/255, green: 102/255, blue: 68/255)
    )

    // MARK: Dark (Deep Emerald)
    private static let darkPalette = Palette(
        bg: Color(red: 12/255, green: 28/255, blue: 22/255),          // #0C1C16
        surface: Color(red: 22/255, green: 44/255, blue: 36/255),     // #162C24
        surfaceSecondary: Color(red: 27/255, green: 52/255, blue: 42/255), // #1B342A
        glass: Color(red: 22/255, green: 60/255, blue: 42/255).opacity(0.75),
        glassBorder: Color(red: 50/255, green: 100/255, blue: 75/255).opacity(0.4),
        accent: Color(red: 80/255, green: 230/255, blue: 150/255),    // #50E696
        accentSoft: Color(red: 30/255, green: 80/255, blue: 55/255),  // #1E5037
        accentGlow: Color(red: 80/255, green: 230/255, blue: 150/255).opacity(0.15),
        text: Color(red: 238/255, green: 250/255, blue: 243/255),     // #EEFAF3
        textSecondary: Color(red: 171/255, green: 197/255, blue: 182/255), // #ABC5B6
        textTertiary: Color(red: 171/255, green: 197/255, blue: 182/255).opacity(0.5),
        textInverse: Color(red: 20/255, green: 41/255, blue: 33/255),
        shadow: Color.black.opacity(0.3),
        divider: Color(red: 50/255, green: 80/255, blue: 66/255),
        error: Color(red: 255/255, green: 100/255, blue: 100/255),
        success: Color(red: 80/255, green: 230/255, blue: 150/255)
    )
}

// MARK: - Shared start-style background
struct HomeBackground: View {
    @Environment(\.colorScheme) private var colorScheme

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        ZStack {
            LinearGradient(
                colors: [palette.backgroundTop, palette.backgroundBottom],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            RadialGradient(
                colors: [palette.orbGlow.opacity(0.20), .clear],
                center: UnitPoint(x: 0.50, y: 0.28),
                startRadius: 20,
                endRadius: 460
            )
        }
        .ignoresSafeArea()
    }
}

// MARK: - Environment key for theme
private struct ThemeKey: EnvironmentKey {
    static let defaultValue = Theme.palette(for: .light)
}

extension EnvironmentValues {
    var theme: Theme.Palette {
        get { self[ThemeKey.self] }
        set { self[ThemeKey.self] = newValue }
    }
}

// MARK: - View Modifier: Apply theme to view
struct ThemeModifier: ViewModifier {
    @Environment(\.colorScheme) var colorScheme

    func body(content: Content) -> some View {
        content
            .environment(\.theme, Theme.palette(for: colorScheme))
    }
}

extension View {
    func withTheme() -> some View {
        modifier(ThemeModifier())
    }
}

// MARK: - Glass surface (adapts per theme)
struct GlassSurface: ViewModifier {
    @Environment(\.theme) var theme
    var radius: CGFloat = 20

    func body(content: Content) -> some View {
        content
            .background(theme.glass)
            .clipShape(RoundedRectangle(cornerRadius: radius))
            .overlay(
                RoundedRectangle(cornerRadius: radius)
                    .stroke(theme.glassBorder, lineWidth: 1)
            )
            .shadow(color: theme.shadow, radius: 12, y: 4)
    }
}

extension View {
    func glass(radius: CGFloat = 20) -> some View {
        modifier(GlassSurface(radius: radius))
    }
}

// MARK: - Liquid Glass surface with an opaque accessibility fallback
struct LiquidGlassSurface: ViewModifier {
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    let radius: CGFloat
    let tint: Color
    let fallback: Color
    let border: Color
    let interactive: Bool

    @ViewBuilder
    func body(content: Content) -> some View {
        if #available(iOS 26.0, *), !reduceTransparency {
            content
                .glassEffect(.regular.tint(tint).interactive(interactive), in: .rect(cornerRadius: radius))
        } else {
            content
                .background(fallback, in: .rect(cornerRadius: radius))
                .overlay {
                    RoundedRectangle(cornerRadius: radius)
                        .stroke(border, lineWidth: 1)
                }
        }
    }
}

extension View {
    func liquidGlass(
        radius: CGFloat = 20,
        tint: Color,
        fallback: Color,
        border: Color,
        interactive: Bool = false
    ) -> some View {
        modifier(LiquidGlassSurface(radius: radius, tint: tint, fallback: fallback, border: border, interactive: interactive))
    }
}

// MARK: - Primary Button Style
struct PrimaryButton: ButtonStyle {
    @Environment(\.theme) var theme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 15, weight: .semibold))
            .padding(.horizontal, 20)
            .padding(.vertical, 14)
            .frame(maxWidth: .infinity)
            .background(theme.accent)
            .foregroundColor(theme.textInverse)
            .clipShape(Capsule())
            .opacity(configuration.isPressed ? 0.83 : 1)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.97 : 1)
            .animation(reduceMotion ? nil : .spring(response: 0.3, dampingFraction: 0.7), value: configuration.isPressed)
    }
}

// MARK: - Secondary Button Style
struct SecondaryButton: ButtonStyle {
    @Environment(\.theme) var theme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 15, weight: .semibold))
            .padding(.horizontal, 20)
            .padding(.vertical, 14)
            .frame(maxWidth: .infinity)
            .background(theme.glass)
            .foregroundColor(theme.text)
            .clipShape(Capsule())
            .overlay(Capsule().stroke(theme.glassBorder, lineWidth: 1))
            .opacity(configuration.isPressed ? 0.83 : 1)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.97 : 1)
            .animation(reduceMotion ? nil : .spring(response: 0.3, dampingFraction: 0.7), value: configuration.isPressed)
    }
}

struct PressFeedbackStyle: ButtonStyle {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .opacity(configuration.isPressed ? 0.82 : 1)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.96 : 1)
            .animation(reduceMotion ? nil : .easeOut(duration: 0.16), value: configuration.isPressed)
    }
}
