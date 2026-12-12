(function () {
  const { createApp } = Vue;

  createApp({
    components: {
      InboundHallView: window.InboundHallView,
      LedgerDeckView: window.LedgerDeckView,
      RejectGalleryView: window.RejectGalleryView,
      SegCatalogTreeView: window.SegCatalogTreeView,
    },
    data: function () {
      return {
        tab: "inbound",
        login: "mllp01",
        password: "mllp01",
        profile: null,
        error: "",
        refreshTick: 0,
        health: null,
        healthTimer: null,
      };
    },
    mounted: function () {
      if (window.MllpApi.getToken()) {
        this.bootstrap();
      }
      this.pollHealth();
      this.healthTimer = setInterval(this.pollHealth, 3000);
    },
    beforeUnmount: function () {
      if (this.healthTimer) {
        clearInterval(this.healthTimer);
      }
    },
    computed: {
      healthLamp: function () {
        if (!this.health) {
          return { cls: "lamp unknown", label: "健康灯 · 探测中" };
        }
        if (this.health.lamp === "red") {
          return { cls: "lamp red", label: "健康灯 · 爆深熔断" };
        }
        if (this.health.lamp === "amber") {
          return { cls: "lamp amber", label: "健康灯 · 逼近软阈" };
        }
        return { cls: "lamp green", label: "健康灯 · 在途正常" };
      },
    },
    methods: {
      fmtIssues: function (issues) {
        return window.MllpFmt.formatIssues(issues);
      },
      pollHealth: async function () {
        const res = await window.MllpApi.health();
        if (res.status === 200) {
          this.health = res.data;
        }
      },
      bootstrap: async function () {
        const res = await window.MllpApi.me();
        if (res.status === 200 && res.data.profile) {
          this.profile = res.data.profile;
        } else {
          window.MllpApi.setToken("");
          this.profile = null;
        }
      },
      doLogin: async function () {
        this.error = "";
        const res = await window.MllpApi.login(this.login, this.password);
        if (res.data && res.data.ok) {
          window.MllpApi.setToken(res.data.token);
          this.profile = res.data.profile;
        } else {
          this.error = (res.data && res.data.error) || "登录失败";
        }
      },
      logout: function () {
        window.MllpApi.setToken("");
        this.profile = null;
      },
      onIngested: function () {
        this.refreshTick += 1;
      },
    },
    template: `
    <div class="shell">
      <header class="topbar">
        <div>
          <h1>MLLPBench 医院接口机</h1>
          <p class="muted">HL7 v2 · MLLP 0x0B/0x1C0x0D · 消息落地册与拒收廊</p>
        </div>
        <div class="topbar-right">
          <span v-if="profile" :class="healthLamp.cls" :title="health ? '在途深度 ' + health.depth + ' / 硬上限 ' + health.hard_limit : ''">
            <i class="lamp-dot"></i>{{ healthLamp.label }}
          </span>
          <div v-if="profile" class="user-chip">
            {{ profile.display_name }}
            <button class="link" @click="logout">退出</button>
          </div>
        </div>
      </header>
      <div v-if="!profile" class="login-card panel">
        <h2>值班登录</h2>
        <label>账号</label>
        <input v-model="login" />
        <label>口令</label>
        <input v-model="password" type="password" />
        <button @click="doLogin">进入控制台</button>
        <p class="error" v-if="error">{{ error }}</p>
      </div>
      <div v-else class="main-layout">
        <nav class="tabs">
          <button :class="{active: tab==='inbound'}" @click="tab='inbound'">入站大厅</button>
          <button :class="{active: tab==='ledger'}" @click="tab='ledger'">落地册</button>
          <button :class="{active: tab==='reject'}" @click="tab='reject'">拒收廊</button>
          <button :class="{active: tab==='catalog'}" @click="tab='catalog'">段型目录</button>
        </nav>
        <InboundHallView v-show="tab==='inbound'" :token-ready="!!profile" @ingested="onIngested" />
        <LedgerDeckView v-show="tab==='ledger'" :refresh-tick="refreshTick" />
        <RejectGalleryView v-show="tab==='reject'" :refresh-tick="refreshTick" />
        <SegCatalogTreeView v-show="tab==='catalog'" />
      </div>
    </div>
    `,
  }).mount("#app");
})();