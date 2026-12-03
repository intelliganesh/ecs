import { defineConfig } from '/Users/apple/Desktop/ESC/frontend/node_modules/vite/dist/node/index.js'
import react from '/Users/apple/Desktop/ESC/frontend/node_modules/@vitejs/plugin-react/dist/index.js'
export default defineConfig({root:'/Users/apple/Desktop/ESC/frontend',plugins:[react()],server:{host:'127.0.0.1',port:5176,strictPort:true,proxy:{'/api':'http://127.0.0.1:8002'}}})
