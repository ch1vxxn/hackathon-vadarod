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

    // Mirrored from apps/web/my-project/src/assets/main.css.
    private static let lightHomePalette = home(lightPalette, orb: 0x6bf293, ring: 0x167f60)
    private static let darkHomePalette = home(darkPalette, orb: 0x76f8b5, ring: 0x35bd8f)

    private static func home(_ palette: Palette, orb: UInt32, ring: UInt32) -> HomePalette {
        HomePalette(
            backgroundTop: palette.bg, backgroundBottom: palette.accentSoft,
            text: palette.text, textSecondary: palette.textSecondary, accent: palette.accent,
            onAccent: palette.textInverse, orbGlow: color(orb), ring: color(ring),
            glassTint: palette.accentSoft.opacity(0.38), glassFallback: palette.surface,
            glassBorder: palette.divider
        )
    }

    static func color(_ rgb: UInt32) -> Color {
        Color(red: Double(rgb >> 16) / 255, green: Double((rgb >> 8) & 255) / 255,
              blue: Double(rgb & 255) / 255)
    }

    // MARK: Light (Banking Emerald)
    private static let lightPalette = Palette(
        bg: color(0xf7faf8),
        surface: .white,
        surfaceSecondary: color(0xecf7ef),
        glass: Color.white.opacity(0.7),
        glassBorder: color(0xdce7df),
        accent: Color(red: 8/255, green: 102/255, blue: 68/255),      // #086644
        accentSoft: Color(red: 225/255, green: 243/255, blue: 232/255), // #E1F3E8
        accentGlow: Color(red: 8/255, green: 102/255, blue: 68/255).opacity(0.12),
        text: Color(red: 20/255, green: 41/255, blue: 33/255),        // #142921
        textSecondary: Color(red: 84/255, green: 106/255, blue: 96/255), // #546A60
        textTertiary: Color(red: 84/255, green: 106/255, blue: 96/255).opacity(0.55),
        textInverse: .white,
        shadow: Color(red: 33/255, green: 74/255, blue: 49/255).opacity(0.08),
        divider: color(0xdce7df),
        error: Color(red: 200/255, green: 50/255, blue: 50/255),
        success: Color(red: 8/255, green: 102/255, blue: 68/255)
    )

    // MARK: Dark (Deep Emerald)
    private static let darkPalette = Palette(
        bg: color(0x102019),
        surface: color(0x172c24),
        surfaceSecondary: color(0x1c3528),
        glass: Color(red: 22/255, green: 60/255, blue: 42/255).opacity(0.75),
        glassBorder: color(0x334a40),
        accent: color(0x8ee3b3),
        accentSoft: color(0x254a36),
        accentGlow: color(0x8ee3b3).opacity(0.15),
        text: Color(red: 238/255, green: 250/255, blue: 243/255),     // #EEFAF3
        textSecondary: Color(red: 171/255, green: 197/255, blue: 182/255), // #ABC5B6
        textTertiary: Color(red: 171/255, green: 197/255, blue: 182/255).opacity(0.5),
        textInverse: color(0x09271c),
        shadow: Color.black.opacity(0.3),
        divider: color(0x334a40),
        error: Color(red: 255/255, green: 100/255, blue: 100/255),
        success: color(0x8ee3b3)
    )
}

// MARK: - Shared start-style background
struct HomeBackground: View {
    @Environment(\.colorScheme) private var colorScheme

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        GeometryReader { geometry in
            let scale = max(geometry.size.width, geometry.size.height)
            ZStack {
                palette.backgroundTop
                RadialGradient(
                    colors: [palette.backgroundBottom.opacity(colorScheme == .dark ? 0.7 : 0.85), .clear],
                    center: .topTrailing, startRadius: 0, endRadius: scale * 0.70
                )
                RadialGradient(
                    colors: [Theme.color(0x5cddb5).opacity(colorScheme == .dark ? 0.17 : 0.23), .clear],
                    center: .bottomTrailing, startRadius: 0, endRadius: scale * 0.63
                )
                EmeraldRays(strength: colorScheme == .dark ? 0.62 : 0.55)
            }
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// The same daylight beams used behind the web shell and hero, scaled to their container.
struct EmeraldRays: View {
    var strength: Double

    var body: some View {
        GeometryReader { geometry in
            let width = geometry.size.width
            let height = geometry.size.height
            let span = max(width, height)
            ZStack {
                beam(span: span, width: width, height: height, heightRatio: 0.22, offsetRatio: -0.07,
                     tint: Theme.color(0xbfffc6), opacity: 0.62)
                beam(span: span, width: width, height: height, heightRatio: 0.08, offsetRatio: 0.19,
                     tint: Theme.color(0x95ffd9), opacity: 0.56)
            }
            .frame(width: width, height: height)
        }
        .clipped()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    private func beam(span: CGFloat, width: CGFloat, height: CGFloat, heightRatio: CGFloat,
                      offsetRatio: CGFloat, tint: Color, opacity: Double) -> some View {
        Ellipse()
            .fill(LinearGradient(colors: [.clear, tint.opacity(strength * opacity), .clear],
                                 startPoint: .bottom, endPoint: .top))
            .frame(width: span * 1.45, height: height * heightRatio)
            .rotationEffect(.degrees(-34))
            .blur(radius: max(8, height * 0.09))
            .offset(x: width * 0.26, y: height * offsetRatio)
    }
}

private struct EmeraldSurface<S: InsettableShape>: ViewModifier {
    let shape: S
    let material: Material?
    @Environment(\.theme) private var theme
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    func body(content: Content) -> some View {
        content
            .background {
                if let material, !reduceTransparency {
                    shape.fill(material)
                        .overlay { shape.fill(theme.surface.opacity(scheme == .dark ? 0.78 : 0.63)) }
                } else {
                    shape.fill(reduceTransparency ? theme.surface : theme.glass)
                }
            }
            .overlay {
                shape.strokeBorder(theme.divider.opacity(scheme == .dark ? 0.64 : 0.75), lineWidth: 1)
                    .allowsHitTesting(false)
            }
            .shadow(color: theme.shadow, radius: 11, x: 0, y: 5)
    }
}

extension View {
    func emeraldSurface<S: InsettableShape>(_ shape: S, material: Material? = nil) -> some View {
        modifier(EmeraldSurface(shape: shape, material: material))
    }
}

struct EmeraldIcon: View {
    let symbol: String
    var emphasized = false
    @Environment(\.theme) private var theme

    var body: some View {
        Image(systemName: symbol)
            .font(.body.weight(.semibold))
            .frame(width: 46, height: 46)
            .foregroundStyle(emphasized ? theme.textInverse : theme.accent)
            .background {
                if emphasized { Circle().fill(theme.accent) }
                else { Circle().fill(theme.accentSoft.opacity(0.65)) }
            }
            .contentShape(Circle())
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
