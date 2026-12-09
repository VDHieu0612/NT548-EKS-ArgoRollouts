import app from './server.js';
import { PORT } from './config/utils.js';

const port = PORT || 5000;

app.listen(port, () => {
  console.log(`Server is running on port ${port}`);
});
