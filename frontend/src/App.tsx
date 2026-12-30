import { lazy, type ReactNode, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { Providers } from '@/app/providers'
import { AuthSync } from '@/components/auth/AuthSync'
import { FullWidthLayout } from '@/components/layout/FullWidthLayout'
import { Layout } from '@/components/layout/Layout'
import { ScrollToTop } from '@/components/layout/ScrollToTop'
import { PageLoader } from '@/components/ui/page-loader'
import { usePageTitle } from '@/hooks/usePageTitle'
import { useBrokerStore } from '@/stores/brokerStore'
import { GoLiveQuestion } from '@/sudarshan/mode/GoLiveQuestion' // SUDARSHAN E50
import { PerMode } from '@/sudarshan/mode/PerMode' // SUDARSHAN E53
import { AppPhone } from '@/sudarshan/push/AppPhone' // SUDARSHAN M10.6 (D13)

// Lazy load all pages for code splitting
// Public pages
const Home = lazy(() => import('@/pages/Home'))
const PortfolioBacktester = lazy(() => import('@/pages/PortfolioBacktester'))
const Portfolio = lazy(() => import('@/sudarshan/pages/Portfolio')) // SUDARSHAN M7.18
const PortfolioBacktesterResults = lazy(() => import('@/pages/PortfolioBacktesterResults'))
const SipBacktester = lazy(() => import('@/pages/SipBacktester'))
const SectorRotation = lazy(() => import('@/pages/SectorRotation'))
const SipBacktesterResults = lazy(() => import('@/pages/SipBacktesterResults'))
const PortfolioAnalyzer = lazy(() => import('@/pages/PortfolioAnalyzer'))
const Faq = lazy(() => import('@/pages/Faq'))
const Setup = lazy(() => import('@/pages/Setup'))
const Login = lazy(() => import('@/pages/Login'))
const ResetPassword = lazy(() => import('@/pages/ResetPassword'))
const Download = lazy(() => import('@/pages/Download'))
const ServerError = lazy(() => import('@/pages/ServerError'))
const RateLimited = lazy(() => import('@/pages/RateLimited'))
// Device sign-in: the approval page a device's link opens (outside Layout, for phones)
const DeviceApprove = lazy(() => import('@/pages/DeviceApprove'))
const NotFound = lazy(() => import('@/pages/NotFound'))

// Broker auth
const BrokerSelect = lazy(() => import('@/pages/BrokerSelect'))
const BrokerConfig = lazy(() => import('@/pages/BrokerConfig'))
const BrokerTOTP = lazy(() => import('@/pages/BrokerTOTP'))
const SamcoAuth = lazy(() => import('@/pages/SamcoAuth'))

// Main pages
const Dashboard = lazy(() => import('@/pages/Dashboard'))
const Positions = lazy(() => import('@/pages/Positions'))
const OrderBook = lazy(() => import('@/pages/OrderBook'))
const TradeBook = lazy(() => import('@/pages/TradeBook'))
const Holdings = lazy(() => import('@/pages/Holdings'))
const Token = lazy(() => import('@/pages/Token'))
const Search = lazy(() => import('@/pages/Search'))
const ApiKey = lazy(() => import('@/pages/ApiKey'))
const AgentIndex = lazy(() => import('@/pages/agent/AgentIndex'))
const AgentConfig = lazy(() => import('@/pages/agent/AgentConfig'))
const AgentAutomations = lazy(() => import('@/pages/agent/AgentAutomations'))
const Profile = lazy(() => import('@/pages/Profile'))
const About = lazy(() => import('@/sudarshan/pages/About'))
const MasterContract = lazy(() => import('@/pages/MasterContract'))
const ActionCenter = lazy(() => import('@/pages/ActionCenter'))
const AutoLogin = lazy(() => import('@/sudarshan/pages/AutoLogin')) // SUDARSHAN M2.20
const Watchlist = lazy(() => import('@/sudarshan/pages/Watchlist')) // SUDARSHAN M8.2
const MarketAlerts = lazy(() => import('@/sudarshan/pages/MarketAlerts')) // SUDARSHAN M10
const Screener = lazy(() => import('@/sudarshan/pages/Screener')) // SUDARSHAN M9
const Risk = lazy(() => import('@/sudarshan/pages/Risk')) // SUDARSHAN M20.7
const Automation = lazy(() => import('@/sudarshan/pages/Automation')) // SUDARSHAN M12.1
const System = lazy(() => import('@/sudarshan/pages/System')) // SUDARSHAN M20.8
const Features = lazy(() => import('@/sudarshan/system/switches/Features')) // SUDARSHAN D25
const Journal = lazy(() => import('@/sudarshan/pages/Journal')) // SUDARSHAN M14
const Reports = lazy(() => import('@/sudarshan/pages/Reports')) // SUDARSHAN M15.10
const Trinetra = lazy(() => import('@/sudarshan/pages/Trinetra')) // SUDARSHAN M13.7
const PhoneNotifications = lazy(() => import('@/sudarshan/push/PhoneNotifications')) // SUDARSHAN M10.6

// SUDARSHAN P6 D2 (M2.7): the family view, a separate shell of view-only screens, and the owner's
// Family page. The family screens are the viewer's, so they never mount the owner's providers.
const FamilyLayout = lazy(() =>
  import('@/sudarshan/family/FamilyLayout').then((m) => ({ default: m.FamilyLayout }))
)
const FamilyDashboard = lazy(() => import('@/sudarshan/family/pages/FamilyDashboard'))
const FamilyPositions = lazy(() => import('@/sudarshan/family/pages/FamilyPositions'))
const FamilyHoldings = lazy(() => import('@/sudarshan/family/pages/FamilyHoldings'))
const FamilyOrders = lazy(() => import('@/sudarshan/family/pages/FamilyOrders'))
const FamilyTrades = lazy(() => import('@/sudarshan/family/pages/FamilyTrades'))
const FamilyWatchlist = lazy(() => import('@/sudarshan/family/pages/FamilyWatchlist'))
const FamilyPortfolio = lazy(() => import('@/sudarshan/family/pages/FamilyPortfolio'))
const FamilyChart = lazy(() => import('@/sudarshan/family/pages/FamilyChart'))
const FamilyChain = lazy(() => import('@/sudarshan/family/pages/FamilyChain'))
const FamilyScans = lazy(() => import('@/sudarshan/family/pages/FamilyScans'))
const FamilyJournal = lazy(() => import('@/sudarshan/family/pages/FamilyJournal'))
const FamilyGoals = lazy(() => import('@/sudarshan/family/pages/FamilyGoals'))
const FamilySettings = lazy(() => import('@/sudarshan/family/pages/FamilySettings'))
const FamilyLogin = lazy(() => import('@/sudarshan/family/pages/FamilyLogin'))
const FamilyJoin = lazy(() => import('@/sudarshan/family/pages/FamilyJoin'))
const FamilyMembers = lazy(() => import('@/sudarshan/pages/FamilyMembers'))
const SeeAsMember = lazy(() => import('@/sudarshan/family/preview/SeeAsMember'))
const ConnectedDevices = lazy(() => import('@/pages/ConnectedDevices'))

// Platform pages
const Platforms = lazy(() => import('@/pages/Platforms'))
const TradingView = lazy(() => import('@/pages/TradingView'))
const GoCharting = lazy(() => import('@/pages/GoCharting'))
const PnLTracker = lazy(() => import('@/pages/PnLTracker'))

// Sandbox & Analyzer
const Sandbox = lazy(() => import('@/pages/Sandbox'))
const SandboxPnL = lazy(() => import('@/pages/SandboxPnL'))
const SandboxCommissions = lazy(() => import('@/pages/SandboxCommissions'))
const SandboxCalculator = lazy(() => import('@/pages/SandboxCalculator'))
const Analyzer = lazy(() => import('@/pages/Analyzer'))
const WebSocketTest = lazy(() => import('@/pages/WebSocketTest'))
const WebSocketOrder = lazy(() => import('@/pages/WebSocketOrder'))
const ChartTest = lazy(() => import('@/pages/ChartTest'))
const Playground = lazy(() => import('@/pages/Playground'))
const Trading = lazy(() => import('@/pages/Trading'))
const PhoneChart = lazy(() => import('@/sudarshan/chart/ChartPage')) // SUDARSHAN M4.15
const OrderFlow = lazy(() => import('@/sudarshan/pages/OrderFlow')) // SUDARSHAN M4.19
const OptionsPage = lazy(() => import('@/sudarshan/options/OptionsPage')) // SUDARSHAN M11.1
const QuickOrderPage = lazy(() => import('@/sudarshan/scalp/QuickOrderPage')) // SUDARSHAN M5.22
const MarketPage = lazy(() => import('@/sudarshan/market/MarketPage')) // SUDARSHAN D24
const Historify = lazy(() => import('@/pages/Historify'))
const HistorifyCharts = lazy(() => import('@/pages/HistorifyCharts'))

// Tools & Option Chain
const Tools = lazy(() => import('@/pages/Tools'))
const OptionChain = lazy(() => import('@/pages/OptionChain'))
const IVChart = lazy(() => import('@/pages/IVChart'))
const Scalping = lazy(() => import('@/pages/Scalping'))
const OITracker = lazy(() => import('@/pages/OITracker'))
const OIRange = lazy(() => import('@/pages/OIRange'))
const GammaDensity = lazy(() => import('@/pages/GammaDensity'))
const MaxPain = lazy(() => import('@/pages/MaxPain'))
const StraddleChart = lazy(() => import('@/pages/StraddleChart'))
const CustomStraddle = lazy(() => import('@/pages/CustomStraddle'))
const VolSurface = lazy(() => import('@/pages/VolSurface'))
const GEXDashboard = lazy(() => import('@/pages/GEXDashboard'))
const StrikeProfile = lazy(() => import('@/pages/StrikeProfile'))
const IVSmile = lazy(() => import('@/pages/IVSmile'))
const OIProfile = lazy(() => import('@/pages/OIProfile'))
const Arbitrage = lazy(() => import('@/pages/Arbitrage'))
const StrategyBuilder = lazy(() => import('@/pages/StrategyBuilder'))
const StrategyPortfolio = lazy(() => import('@/pages/StrategyPortfolio'))

// Python Strategy pages
const PythonStrategyIndex = lazy(() => import('@/pages/python-strategy/PythonStrategyIndex'))
const NewPythonStrategy = lazy(() => import('@/pages/python-strategy/NewPythonStrategy'))
const EditPythonStrategy = lazy(() => import('@/pages/python-strategy/EditPythonStrategy'))
const PythonStrategyLogs = lazy(() => import('@/pages/python-strategy/PythonStrategyLogs'))
const SchedulePythonStrategy = lazy(() => import('@/pages/python-strategy/SchedulePythonStrategy'))
const PythonStrategyGuide = lazy(() => import('@/pages/python-strategy/PythonStrategyGuide'))

// Strategy module: multi-leg options strategies with risk management
const StrategyList = lazy(() => import('@/pages/strategy/List'))
const StrategyWizard = lazy(() => import('@/pages/strategy/Wizard'))
const StrategyDetail = lazy(() => import('@/pages/strategy/Detail'))
const StrategyEdit = lazy(() => import('@/pages/strategy/Edit'))

// Chartink pages
const ChartinkIndex = lazy(() => import('@/pages/chartink/ChartinkIndex'))
const NewChartinkStrategy = lazy(() => import('@/pages/chartink/NewChartinkStrategy'))
const ViewChartinkStrategy = lazy(() => import('@/pages/chartink/ViewChartinkStrategy'))
const ConfigureChartinkSymbols = lazy(() => import('@/pages/chartink/ConfigureChartinkSymbols'))

// Flow pages
const FlowIndex = lazy(() => import('@/pages/flow/FlowIndex'))
const FlowEditor = lazy(() => import('@/pages/flow/FlowEditor'))
const FlowKeyboardShortcuts = lazy(() => import('@/pages/flow/FlowKeyboardShortcuts'))

// Leverage page (crypto brokers only)
const Leverage = lazy(() => import('@/pages/Leverage'))

/** Route guard: only renders children if leverage_config is true, else redirects to dashboard */
function LeverageRoute() {
  const capabilities = useBrokerStore((s) => s.capabilities)
  if (!capabilities?.leverage_config) {
    return <Navigate to="/dashboard" replace />
  }
  return <Leverage />
}

/** Route guard: hide Holdings for crypto brokers (no equity holdings concept) */
function HoldingsRoute() {
  const capabilities = useBrokerStore((s) => s.capabilities)
  if (capabilities?.broker_type === 'crypto') {
    return <Navigate to="/dashboard" replace />
  }
  return <Holdings />
}

// Admin pages
const AdminIndex = lazy(() => import('@/pages/admin/AdminIndex'))
const FreezeQty = lazy(() => import('@/pages/admin/FreezeQty'))
const Holidays = lazy(() => import('@/pages/admin/Holidays'))
const MarketTimings = lazy(() => import('@/pages/admin/MarketTimings'))
const Diagnostics = lazy(() => import('@/pages/admin/Diagnostics'))
const RemoteMcp = lazy(() => import('@/pages/admin/RemoteMcp'))
const DeviceSignIn = lazy(() => import('@/pages/admin/DeviceSignIn'))

// Telegram pages
const TelegramIndex = lazy(() => import('@/pages/telegram/TelegramIndex'))
const TelegramConfig = lazy(() => import('@/pages/telegram/TelegramConfig'))
const TelegramUsers = lazy(() => import('@/pages/telegram/TelegramUsers'))
const TelegramAnalytics = lazy(() => import('@/pages/telegram/TelegramAnalytics'))

// WhatsApp pages
const WhatsAppIndex = lazy(() => import('@/pages/whatsapp/WhatsAppIndex'))

// Alert channels: every channel on /alerts, Slack and Discord setup
const AlertsIndex = lazy(() => import('@/pages/alerts/AlertsIndex'))
const WebhookChannelSetup = lazy(() => import('@/pages/alerts/WebhookChannelSetup'))

// Logs & Monitoring pages
const LogsIndex = lazy(() => import('@/pages/LogsIndex'))
const LiveLogs = lazy(() => import('@/pages/Logs'))
const SecurityDashboard = lazy(() => import('@/pages/monitoring/SecurityDashboard'))
const TrafficDashboard = lazy(() => import('@/pages/monitoring/TrafficDashboard'))
const LatencyDashboard = lazy(() => import('@/pages/monitoring/LatencyDashboard'))
const HealthMonitor = lazy(() => import('@/pages/HealthMonitor'))

/** SUDARSHAN E53: a page of one book starts anew when the app goes from Live to Analyze or back. */
const perMode = (page: ReactNode) => <PerMode>{page}</PerMode>

function PageTitleUpdater() {
  usePageTitle()
  return null
}

function App() {
  return (
    <Providers>
      <BrowserRouter>
        <PageTitleUpdater />
        <ScrollToTop />
        <AppPhone /> {/* SUDARSHAN M10.6 (D13): a tapped notification, this phone's address */}
        <GoLiveQuestion /> {/* SUDARSHAN E50: "Switch to Live?", whichever page's switch asks */}
        <AuthSync>
          <Suspense fallback={<PageLoader />}>
            <Routes>
              {/* Public routes */}
              <Route path="/" element={<Home />} />
              <Route path="/faq" element={<Faq />} />
              <Route path="/setup" element={<Setup />} />
              <Route path="/login" element={<Login />} />
              <Route path="/reset-password" element={<ResetPassword />} />
              <Route path="/download" element={<Download />} />
              {/* SUDARSHAN P6 D2: the family view. Public sign-in and join pages, then the
                  shell, which reads its own session and sends a signed-out phone to the login. */}
              <Route path="/family/login" element={<FamilyLogin />} />
              <Route path="/family/join/:code" element={<FamilyJoin />} />
              <Route path="/family" element={<FamilyLayout />}>
                <Route index element={<FamilyDashboard />} />
                <Route path="positions" element={<FamilyPositions />} />
                <Route path="holdings" element={<FamilyHoldings />} />
                <Route path="orders" element={<FamilyOrders />} />
                <Route path="trades" element={<FamilyTrades />} />
                <Route path="watchlist" element={<FamilyWatchlist />} />
                <Route path="portfolio" element={<FamilyPortfolio />} />
                <Route path="chart" element={<FamilyChart />} />
                <Route path="chain" element={<FamilyChain />} />
                <Route path="scans" element={<FamilyScans />} />
                <Route path="journal" element={<FamilyJournal />} />
                <Route path="goals" element={<FamilyGoals />} />
                <Route path="settings" element={<FamilySettings />} />
              </Route>
              {/* SUDARSHAN D33 (M20.6): the owner's look at what one member sees. It stands in the
                  family's own shell, so outside the owner's Layout; each read is his bridge's, which
                  answers nobody but him. */}
              <Route path="/family-members/see/:memberId/*" element={<SeeAsMember />} />
              <Route path="/error" element={<ServerError />} />
              <Route path="/rate-limited" element={<RateLimited />} />
              {/* Device sign-in approval: public, so a signed-out phone keeps its
                  code through the login and comes back here. */}
              <Route path="/device" element={<DeviceApprove />} />

              {/* Broker auth routes */}
              <Route path="/broker" element={<BrokerSelect />} />
              <Route path="/broker/config" element={<BrokerConfig />} />
              <Route path="/broker/:broker/totp" element={<BrokerTOTP />} />
              <Route path="/broker/samco/auth" element={<SamcoAuth />} />
              {/* Dynamic broker TOTP routes for all supported brokers */}
              <Route path="/:broker/auth" element={<BrokerTOTP />} />

              {/* Protected routes - requires broker auth */}
              <Route element={<Layout />}>
                <Route path="/dashboard" element={perMode(<Dashboard />)} />
                {/* SUDARSHAN M8.2: the phone-first watchlist */}
                <Route path="/watchlist" element={<Watchlist />} />
                {/* SUDARSHAN M11.1: the option chain on the phone; a bare /options opens the last one. */}
                <Route path="/options" element={<OptionsPage />} />
                <Route path="/options/:exchange/:underlying" element={<OptionsPage />} />
                {/* SUDARSHAN M5.22: buying index options on the phone; it ships off. */}
                <Route path="/quick-order" element={<QuickOrderPage />} />
                {/* SUDARSHAN D24: FII and DII, and what moves NIFTY */}
                <Route path="/market" element={<MarketPage />} />
                {/* SUDARSHAN M9: the screener */}
                <Route path="/screener" element={<Screener />} />
                <Route path="/positions" element={perMode(<Positions />)} />
                <Route path="/orderbook" element={perMode(<OrderBook />)} />
                <Route path="/tradebook" element={perMode(<TradeBook />)} />
                <Route path="/holdings" element={perMode(<HoldingsRoute />)} />
                {/* Search routes - match Flask /search/* routes */}
                <Route path="/search/token" element={<Token />} />
                <Route path="/search" element={<Search />} />
                {/* API Key management */}
                <Route path="/apikey" element={<ApiKey />} />
                {/* Phase 4: Charts & Webhook Configuration */}
                <Route path="/platforms" element={<Platforms />} />
                <Route path="/tradingview" element={<TradingView />} />
                <Route path="/portfolio-backtester" element={<PortfolioBacktester />} />
                <Route
                  path="/portfolio-backtester/results"
                  element={<PortfolioBacktesterResults />}
                />
                {/* SUDARSHAN M7.18: /portfolio is the owner's portfolio page. It was a
                    redirect to the backtester; that page keeps its own path above. */}
                <Route path="/portfolio" element={<Portfolio />} />
                <Route path="/sip-backtester" element={<SipBacktester />} />
                <Route path="/sip-backtester/results" element={<SipBacktesterResults />} />
                <Route path="/portfolio-analyzer" element={<PortfolioAnalyzer />} />
                <Route path="/sector-rotation" element={<SectorRotation />} />
                <Route path="/gocharting" element={<GoCharting />} />
                <Route path="/pnl-tracker" element={perMode(<PnLTracker />)} />
                {/* Phase 4: Sandbox & Analyzer */}
                <Route path="/sandbox" element={<Sandbox />} />
                <Route path="/sandbox/mypnl" element={<SandboxPnL />} />
                <Route path="/sandbox/commissions" element={<SandboxCommissions />} />
                <Route path="/sandbox/calculator" element={<SandboxCalculator />} />
                <Route path="/analyzer" element={<Analyzer />} />
                <Route path="/tools" element={<Tools />} />
                <Route path="/scalping" element={<Scalping />} />
                <Route path="/optionchain" element={<OptionChain />} />
                <Route path="/ivchart" element={<IVChart />} />
                <Route path="/oitracker" element={<OITracker />} />
                <Route path="/oirange" element={<OIRange />} />
                <Route path="/gammadensity" element={<GammaDensity />} />
                <Route path="/maxpain" element={<MaxPain />} />
                <Route path="/straddle" element={<StraddleChart />} />
                <Route path="/straddlepnl" element={<CustomStraddle />} />
                <Route path="/volsurface" element={<VolSurface />} />
                <Route path="/gex" element={<GEXDashboard />} />
                <Route path="/strikeprofile" element={<StrikeProfile />} />
                <Route path="/ivsmile" element={<IVSmile />} />
                <Route path="/oiprofile" element={<OIProfile />} />
                <Route path="/arbitrage" element={<Arbitrage />} />
                <Route path="/strategybuilder" element={<StrategyBuilder />} />
                <Route path="/strategybuilder/portfolio" element={<StrategyPortfolio />} />
                {/* Legacy /tools/strategy paths — redirect to the new route. */}
                <Route
                  path="/tools/strategy"
                  element={<Navigate to="/strategybuilder" replace />}
                />
                <Route
                  path="/tools/strategy/portfolio"
                  element={<Navigate to="/strategybuilder/portfolio" replace />}
                />
                <Route path="/websocket/test" element={<WebSocketTest />} />
                <Route path="/websocket/order" element={<WebSocketOrder />} />
                <Route path="/chart/test" element={<ChartTest />} />
                <Route path="/websocket/test/20" element={<WebSocketTest depthLevel={20} />} />
                <Route path="/websocket/test/30" element={<WebSocketTest depthLevel={30} />} />
                <Route path="/websocket/test/50" element={<WebSocketTest depthLevel={50} />} />
                {/* Phase 6: Python Strategies */}
                <Route path="/python" element={<PythonStrategyIndex />} />
                <Route path="/python/new" element={<NewPythonStrategy />} />
                <Route path="/python/:strategyId/edit" element={<EditPythonStrategy />} />
                <Route path="/python/:strategyId/logs" element={<PythonStrategyLogs />} />
                <Route path="/python/:strategyId/schedule" element={<SchedulePythonStrategy />} />
                <Route path="/python/guide" element={<PythonStrategyGuide />} />
                {/* Strategy module. /strategy/new before /strategy/:id so the
                    literal wins over the parameter. */}
                <Route path="/strategy" element={<StrategyList />} />
                <Route path="/strategy/new" element={<StrategyWizard />} />
                <Route path="/strategy/:strategyId" element={<StrategyDetail />} />
                <Route path="/strategy/:strategyId/edit" element={<StrategyEdit />} />

                {/* Phase 6: Chartink Strategies */}
                <Route path="/chartink" element={<ChartinkIndex />} />
                <Route path="/chartink/new" element={<NewChartinkStrategy />} />
                <Route path="/chartink/:strategyId" element={<ViewChartinkStrategy />} />
                <Route
                  path="/chartink/:strategyId/configure"
                  element={<ConfigureChartinkSymbols />}
                />
                {/* Flow Editor */}
                <Route path="/flow" element={<FlowIndex />} />
                <Route path="/flow/shortcuts" element={<FlowKeyboardShortcuts />} />
                {/* Leverage Configuration (crypto brokers only) */}
                <Route path="/leverage" element={<LeverageRoute />} />
                {/* Phase 7: Admin */}
                <Route path="/admin" element={<AdminIndex />} />
                <Route path="/admin/freeze" element={<FreezeQty />} />
                <Route path="/admin/holidays" element={<Holidays />} />
                <Route path="/admin/timings" element={<MarketTimings />} />
                <Route path="/admin/diagnostics" element={<Diagnostics />} />
                <Route path="/admin/remote-mcp" element={<RemoteMcp />} />
                <Route path="/admin/device-sign-in" element={<DeviceSignIn />} />
                {/* Phase 7: Telegram */}
                <Route path="/telegram" element={<TelegramIndex />} />
                <Route path="/telegram/config" element={<TelegramConfig />} />
                <Route path="/telegram/users" element={<TelegramUsers />} />
                <Route path="/telegram/analytics" element={<TelegramAnalytics />} />
                <Route path="/whatsapp" element={<WhatsAppIndex />} />
                <Route path="/alerts" element={<AlertsIndex />} />
                <Route path="/slack" element={<WebhookChannelSetup channel="slack" />} />
                <Route path="/discord" element={<WebhookChannelSetup channel="discord" />} />
                {/* Phase 7: Logs & Monitoring */}
                <Route path="/logs" element={<LogsIndex />} />
                <Route path="/logs/live" element={<LiveLogs />} />
                <Route path="/logs/sandbox" element={<Analyzer />} />
                <Route path="/logs/security" element={<SecurityDashboard />} />
                <Route path="/logs/traffic" element={<TrafficDashboard />} />
                <Route path="/logs/latency" element={<LatencyDashboard />} />
                <Route path="/health" element={<HealthMonitor />} />
                {/* Phase 7: Settings & Action Center */}
                <Route path="/profile" element={<Profile />} />
                <Route path="/about" element={<About />} />
                <Route path="/master-contract" element={<MasterContract />} />
                <Route path="/action-center" element={<ActionCenter />} />
                {/* SUDARSHAN M2.20: Upstox auto-login */}
                <Route path="/autologin" element={<AutoLogin />} />
                {/* SUDARSHAN M10.3: market alerts (upstream owns /alerts, for /trading's chart alerts) */}
                <Route path="/market-alerts" element={<MarketAlerts />} />
                {/* SUDARSHAN M20.7: Settings > Risk, the kill switch */}
                <Route path="/risk" element={<Risk />} />
                {/* SUDARSHAN M12.1: TradingView strategies through the alert intake */}
                <Route path="/automation" element={<Automation />} />
                {/* SUDARSHAN M20.8: the server's state, and Disconnect the assistant */}
                <Route path="/system" element={<System />} />
                {/* SUDARSHAN M20.8 D25: features on and off from the phone */}
                <Route path="/system/switches" element={<Features />} />
                {/* SUDARSHAN M10.6 (D13): notifications on the owner's own phone */}
                <Route path="/phone-notifications" element={<PhoneNotifications />} />
                {/* SUDARSHAN M14: the trade journal */}
                <Route path="/journal" element={<Journal />} />
                {/* SUDARSHAN M15.10: the reports archive and settings */}
                <Route path="/reports" element={<Reports />} />
                {/* SUDARSHAN M13.7: the TRINETRA view (TRINETRA's published readings, owner only) */}
                <Route path="/trinetra" element={<Trinetra />} />
                {/* SUDARSHAN P6 D2: the owner's Family page (members, invites, privacy) */}
                <Route path="/family-members" element={<FamilyMembers />} />
                {/* Device sign-in: phones and TVs signed in with a code */}
                <Route path="/devices" element={<ConnectedDevices />} />
              </Route>

              {/* Full-width protected routes */}
              <Route element={<FullWidthLayout />}>
                <Route path="/playground" element={<Playground />} />
                <Route path="/trading" element={<Trading />} />
                {/* SUDARSHAN M4.15: the phone chart; a bare /chart opens the last instrument. */}
                <Route path="/chart" element={<PhoneChart />} />
                <Route path="/chart/:exchange/:symbol" element={<PhoneChart />} />
                {/* SUDARSHAN M4.19: who bought and who sold, a phone's height like the chart */}
                <Route path="/order-flow" element={<OrderFlow />} />
                {/* The agent is an application surface, not a document: the
                    thread scrolls inside a fixed viewport with the composer
                    pinned under it, and a conversation sidebar sits beside it.
                    Layout's page-scrolling body cannot hold that, so it draws the
                    app frame itself (AppChrome in fill mode) around a fixed
                    viewport. */}
                <Route path="/agent" element={<AgentIndex />} />
                <Route path="/agent/c/:conversationId" element={<AgentIndex />} />
                <Route path="/agent/inbox" element={<AgentIndex />} />
                {/* Config shares the agent's shell rather than Layout's: the
                    registry and the provider catalog are wide, and a returning
                    operator moves between the two surfaces without the chrome
                    changing under them. */}
                <Route path="/agent/config/:section?" element={<AgentConfig />} />
                <Route path="/agent/config/connectors/:kind/:name" element={<AgentConfig />} />
                <Route path="/agent/automations/:bot?" element={<AgentAutomations />} />
                <Route path="/historify" element={<Historify />} />
                <Route path="/historify/charts" element={<HistorifyCharts />} />
                <Route path="/historify/charts/:symbol" element={<HistorifyCharts />} />
                {/* Flow Editor (full-width for canvas) */}
                <Route path="/flow/editor/:id" element={<FlowEditor />} />
              </Route>

              {/* 404 Not Found */}
              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
        </AuthSync>
      </BrowserRouter>
    </Providers>
  )
}

export default App
