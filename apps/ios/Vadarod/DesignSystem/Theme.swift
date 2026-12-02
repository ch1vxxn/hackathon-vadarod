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

// MARK: - Primary Button Style
struct PrimaryButton: ButtonStyle {
    @Environment(\.theme) var theme
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 15, weight: .semibold))
            .padding(.horizontal, 20)
            .padding(.vertical, 14)
            .frame(maxWidth: .infinity)
            .background(theme.accent)
            .foregroundColor(theme.textInverse)
            .clipShape(Capsule())
            .scaleEffect(configuration.isPressed ? 0.97 : 1)
            .animation(.spring(response: 0.3, dampingFraction: 0.7), value: configuration.isPressed)
    }
}

// MARK: - Secondary Button Style
struct SecondaryButton: ButtonStyle {
    @Environment(\.theme) var theme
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
            .scaleEffect(configuration.isPressed ? 0.97 : 1)
            .animation(.spring(response: 0.3, dampingFraction: 0.7), value: configuration.isPressed)
    }
}