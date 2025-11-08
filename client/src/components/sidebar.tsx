import { Brain, BarChart3, Box, FlaskRound, Book, Settings, User, FileImage, Activity, FolderOpen, Shield } from "lucide-react";
import { Link, useLocation } from "wouter";

interface SidebarProps {
  activeTab: string;
  onTabChange: (tab: string) => void;
}

export default function Sidebar({ activeTab, onTabChange }: SidebarProps) {
  const [location] = useLocation();
  
  const menuItems = [
    { id: "dashboard", label: "Dashboard", icon: BarChart3 },
    { id: "models", label: "Models", icon: Box },
    { id: "api-testing", label: "API Testing", icon: FlaskRound },
    { id: "chart-testing", label: "Chart Tester", icon: FileImage },
    { id: "documentation", label: "Documentation", icon: Book },
    { id: "settings", label: "Settings", icon: Settings },
  ];

  return (
    <div className="w-64 bg-white shadow-sm border-r border-gray-200 flex flex-col">
      <div className="p-6 border-b border-gray-200">
        <div className="flex items-center space-x-3">
          <div className="w-8 h-8 bg-primary rounded-lg flex items-center justify-center">
            <Brain className="text-white text-sm" />
          </div>
          <div>
            <h1 className="font-bold text-xl text-gray-900">FinML Hub</h1>
            <p className="text-xs text-gray-500">Model Management</p>
          </div>
        </div>
      </div>
      
      <nav className="flex-1 p-4">
        <ul className="space-y-2">
          {menuItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            
            return (
              <li key={item.id}>
                <button
                  onClick={() => onTabChange(item.id)}
                  className={`w-full flex items-center space-x-3 px-3 py-2 rounded-lg transition-colors ${
                    isActive
                      ? "bg-blue-50 text-primary font-medium"
                      : "text-gray-600 hover:bg-gray-50"
                  }`}
                >
                  <Icon className="w-5 h-5" />
                  <span>{item.label}</span>
                </button>
              </li>
            );
          })}
          
          {/* Backtesting Link */}
          <li>
            <Link 
              href="/backtesting"
              className={`w-full flex items-center space-x-3 px-3 py-2 rounded-lg transition-colors ${
                location.startsWith("/backtest")
                  ? "bg-blue-50 text-primary font-medium"
                  : "text-gray-600 hover:bg-gray-50"
              }`}
              data-testid="link-backtesting"
            >
              <Activity className="w-5 h-5" />
              <span>Backtesting</span>
            </Link>
          </li>
          
          {/* Portfolio Manager Link */}
          <li>
            <Link 
              href="/portfolios"
              className={`w-full flex items-center space-x-3 px-3 py-2 rounded-lg transition-colors ${
                location === "/portfolios"
                  ? "bg-blue-50 text-primary font-medium"
                  : "text-gray-600 hover:bg-gray-50"
              }`}
              data-testid="link-portfolios"
            >
              <FolderOpen className="w-5 h-5" />
              <span>Portfolios</span>
            </Link>
          </li>
          
          {/* Admin Panel Link */}
          <li>
            <Link 
              href="/admin"
              className={`w-full flex items-center space-x-3 px-3 py-2 rounded-lg transition-colors ${
                location === "/admin"
                  ? "bg-blue-50 text-primary font-medium"
                  : "text-gray-600 hover:bg-gray-50"
              }`}
              data-testid="link-admin"
            >
              <Shield className="w-5 h-5" />
              <span>Admin</span>
            </Link>
          </li>
        </ul>
      </nav>
      
      <div className="p-4 border-t border-gray-200">
        <div className="flex items-center space-x-3">
          <div className="w-8 h-8 bg-gray-300 rounded-full flex items-center justify-center">
            <User className="text-gray-600 text-sm" />
          </div>
          <div className="flex-1">
            <p className="text-sm font-medium text-gray-900">John Analyst</p>
            <p className="text-xs text-gray-500">Data Scientist</p>
          </div>
        </div>
      </div>
    </div>
  );
}
