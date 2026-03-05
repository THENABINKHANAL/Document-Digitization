// App.tsx
import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import Home from './Home';
import Document from './Document';
import { StoreProvider } from './context/StoreContext';
import './App.css';

function App() {
  return (
    <StoreProvider>
    <Router>
      <Routes>
        {/* Main page route */}
        <Route path="/" element={<Home />} />
        {/* Document route */}
        <Route path="/document/:id" element={<Document />} />
        {/* Optional: catch-all fallback */}
        <Route path="*" element={<Home />} />
      </Routes>
    </Router>
    </StoreProvider>
  );
}

export default App;
