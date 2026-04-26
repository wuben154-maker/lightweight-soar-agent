// Main App component - handles router-view and layout
import { auth } from '/static/js/auth.js';
import { applyTheme } from '/static/js/shell.js';

const App = {
  setup() {
    applyTheme();
    const user = auth.getUser();
    return { user };
  },
  template: `
    <router-view />
  `,
};

export default App;
