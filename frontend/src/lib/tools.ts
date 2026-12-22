/**
 * The tool registry, read by the /tools page, the home page, the side rail and
 * the navigation's place lookup.
 *
 * Lives here rather than inside the page so the others can list the tools or
 * state how many exist without importing the page component, and so the number
 * is derived rather than typed: a hardcoded count goes stale the moment a tool
 * is added.
 */
import {
  Activity,
  ArrowLeftRight,
  BarChart3,
  BarChartHorizontal,
  Calculator,
  ChartColumnBig,
  FolderKanban,
  Gauge,
  Grid3x3,
  History,
  Layers3,
  LineChart,
  type LucideIcon,
  Mountain,
  Orbit,
  PieChart,
  PiggyBank,
  Shapes,
  Sigma,
  Spline,
  Table2,
  Target,
} from 'lucide-react'

export interface Tool {
  title: string
  description: string
  href: string
<<<<<<< ours
  /** SUDARSHAN T2: drawn on the brand tint, one look for every tool (no palette per tile). */
  icon: LucideIcon
  /**
   * SUDARSHAN T2: laid out for a phone, listed first there under "Made for the phone". Upstream's
   * tools are wide-screen pages; the phone's option chain joins with its page (O4).
   */
  phone?: boolean
||||||| base
  color: string
=======
>>>>>>> theirs
}

export const tools: Tool[] = [
  {
    title: 'Strategy Builder',
    description:
      'Build multi-leg option strategies with Greeks that move with prices, payoff diagram and what-if simulators',
    href: '/strategybuilder',
<<<<<<< ours
    icon: Shapes,
||||||| base
    color: 'bg-fuchsia-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Strategy Portfolio',
    description: 'Saved strategies across MyTrades and Simulation watchlists',
    href: '/strategybuilder/portfolio',
<<<<<<< ours
    icon: FolderKanban,
||||||| base
    color: 'bg-violet-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Portfolio Backtester',
    description:
      'Backtest a weighted portfolio against an index with real delivery costs, rebalancing rules, crisis periods and a full tearsheet',
    href: '/portfolio-backtester',
<<<<<<< ours
    icon: History,
||||||| base
    color: 'bg-emerald-500',
=======
>>>>>>> theirs
  },
  {
    title: 'SIP Backtester',
    description:
      'What a monthly, weekly or quarterly SIP would actually have returned: XIRR, rupee-cost averaging, start-date sensitivity and how it compares with a lumpsum',
    href: '/sip-backtester',
<<<<<<< ours
    icon: PiggyBank,
||||||| base
    color: 'bg-emerald-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Portfolio Analyzer',
    description:
      'Grade the holdings you actually own: concentration, co-movement, drawdown resilience and behaviour in past crises',
    href: '/portfolio-analyzer',
<<<<<<< ours
    icon: PieChart,
  },
  // SUDARSHAN O9: the phone's own option screen, the one tool laid out for a phone.
  {
    title: 'Options on the phone',
    description:
      'The option chain laid out for a phone: prices, OI, IV and Greeks by strike, with OI, IV and straddle views',
    href: '/options',
    icon: Layers3,
    phone: true,
||||||| base
    color: 'bg-sky-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Sector Rotation',
    description:
      'Which NSE sectors, stocks and indices are leading, weakening, lagging or improving against a benchmark, with daily or weekly trails',
    href: '/sector-rotation',
<<<<<<< ours
    icon: Orbit, // SUDARSHAN T2: an icon on the brand tint, not upstream's colour
||||||| base
    color: 'bg-cyan-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Option Chain',
    description: 'Option chain on ticks, with Greeks, OI data, and quick order placement',
    href: '/optionchain',
<<<<<<< ours
    icon: Table2,
||||||| base
    color: 'bg-emerald-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Option Greeks',
    description: 'Historical IV, Delta, Theta, Vega, and Gamma charts for ATM options',
    href: '/ivchart',
<<<<<<< ours
    icon: Sigma,
||||||| base
    color: 'bg-violet-500',
=======
>>>>>>> theirs
  },
  {
    title: 'OI Tracker',
    description: 'Open Interest analysis with CE/PE OI bars, PCR overlay, and ATM strike marker',
    href: '/oitracker',
<<<<<<< ours
    icon: BarChart3,
||||||| base
    color: 'bg-blue-500',
=======
>>>>>>> theirs
  },
  {
    title: 'OI Range',
    description:
      'Open Interest by strike for a custom range with ATM-relative quick selectors and optional 1-minute auto-refresh',
    href: '/oirange',
<<<<<<< ours
    icon: BarChartHorizontal,
||||||| base
    color: 'bg-sky-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Max Pain',
    description: 'Max Pain strike calculation with visual pain distribution across strikes',
    href: '/maxpain',
<<<<<<< ours
    icon: Target,
||||||| base
    color: 'bg-amber-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Straddle Chart',
    description:
      'Dynamic ATM Straddle chart with rolling strike, Spot, and Synthetic Futures overlay',
    href: '/straddle',
<<<<<<< ours
    icon: LineChart,
||||||| base
    color: 'bg-teal-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Straddle PnL',
    description:
      'Simulated intraday ATM straddle P&L with automated N-point adjustments and trade log',
    href: '/straddlepnl',
<<<<<<< ours
    icon: Calculator,
||||||| base
    color: 'bg-orange-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Vol Surface',
    description: '3D Implied Volatility surface across strikes and expiries from the option chain',
    href: '/volsurface',
<<<<<<< ours
    icon: Mountain,
||||||| base
    color: 'bg-rose-500',
=======
>>>>>>> theirs
  },
  {
    title: 'GEX Dashboard',
    description: 'Gamma Exposure analysis with OI Walls, Net GEX per strike, and top gamma strikes',
    href: '/gex',
<<<<<<< ours
    icon: Gauge,
||||||| base
    color: 'bg-indigo-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Strike Profile',
    description:
      'GEX and DEX heatmap by strike and expiry with per-expiry peaks, gamma flip, call and put walls',
    href: '/strikeprofile',
<<<<<<< ours
    icon: Grid3x3, // SUDARSHAN T2: an icon on the brand tint, not upstream's colour
||||||| base
    color: 'bg-blue-600',
=======
>>>>>>> theirs
  },
  {
    title: 'Gamma Density',
    description:
      'Γ×OI density and convexity zones with intraday & to-expiry views, ATM IV, and ±1σ/±2σ expected-move bands',
    href: '/gammadensity',
<<<<<<< ours
    icon: Activity,
||||||| base
    color: 'bg-lime-500',
=======
>>>>>>> theirs
  },
  {
    title: 'IV Smile',
    description: 'Implied Volatility smile with Call/Put IV curves, ATM IV, and skew analysis',
    href: '/ivsmile',
<<<<<<< ours
    icon: Spline,
||||||| base
    color: 'bg-cyan-500',
=======
>>>>>>> theirs
  },
  {
    title: 'OI Profile',
    description: 'Futures candlestick with OI butterfly and daily OI change across strikes',
    href: '/oiprofile',
<<<<<<< ours
    icon: ChartColumnBig,
||||||| base
    color: 'bg-orange-500',
=======
>>>>>>> theirs
  },
  {
    title: 'Arbitrage',
    description:
      'Futures calendar-spread scanner across NFO & MCX, ranked by executable bid/ask spread % with one-click two-leg orders',
    href: '/arbitrage',
<<<<<<< ours
    icon: ArrowLeftRight,
||||||| base
    color: 'bg-green-600',
=======
>>>>>>> theirs
  },
]
