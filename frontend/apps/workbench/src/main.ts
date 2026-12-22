import { VueQueryPlugin } from "@tanstack/vue-query";
import ElementPlus from "element-plus";
import zhCn from "element-plus/es/locale/lang/zh-cn";
import "element-plus/dist/index.css";
import { createPinia } from "pinia";
import { createApp } from "vue";
import App from "./App.vue";
import { createAppRouter } from "./app/router";
import { queryClient } from "./shared/api/queryClient";
import "./styles/theme.css";
import "./styles/base.css";

createApp(App)
  .use(createPinia())
  .use(createAppRouter())
  .use(VueQueryPlugin, { queryClient })
  .use(ElementPlus, { locale: zhCn })
  .mount("#app");
