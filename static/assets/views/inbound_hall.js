(function () {
  window.InboundHallView = {
    props: ["tokenReady"],
    emits: ["ingested"],
    data: function () {
      return {
        payload: "",
        facility: "LAB",
        busy: false,
        lastReport: null,
        hexPreview: "",
        queue: null,
      };
    },
    mounted: function () {
      this.refreshQueue();
    },
    methods: {
      refreshQueue: async function () {
        const res = await window.MllpApi.queueStats();
        if (res.status === 200) {
          this.queue = res.data;
        }
      },
      submit: async function () {
        if (!this.payload.trim()) {
          return;
        }
        this.busy = true;
        const res = await window.MllpApi.ingestText(this.payload, this.facility);
        this.busy = false;
        if (res.status === 200 && res.data.report) {
          this.lastReport = res.data.report;
          this.$emit("ingested");
          this.refreshQueue();
        }
      },
      loadSample: async function () {
        this.busy = true;
        const res = await window.MllpApi.ingestSample();
        this.busy = false;
        if (res.data && res.data.payload_text) {
          this.payload = res.data.payload_text;
          this.lastReport = res.data.report;
          this.$emit("ingested");
          this.refreshQueue();
        }
      },
    },
    template: `
    <section class="panel inbound-hall">
      <header>
        <h2>入站大厅</h2>
        <p class="muted">粘贴 HL7 文本或加载样本 ORU，经 MLLP 逻辑落册。</p>
      </header>
      <div :class="queue && queue.hard_blown ? 'queue-banner blown' : 'queue-banner'" v-if="queue">
        在途深度：{{ queue.depth }} / 硬上限 {{ queue.hard_limit }}
        <span v-if="queue.hard_blown" class="pill bad">已熔断 · {{ queue.trip_reason }}</span>
        <span v-else :class="queue.soft_green ? 'pill ok' : 'pill warn'">软阈 {{ queue.soft_limit }}</span>
        <span class="muted" v-if="queue.hard_blown">落地册停增，后续字节流即刻丢弃</span>
      </div>
      <label>发送设施</label>
      <select v-model="facility">
        <option value="LAB">检验 LAB</option>
        <option value="REG">挂号 REG</option>
        <option value="RIS">放射 RIS</option>
      </select>
      <label>HL7 载荷</label>
      <textarea v-model="payload" rows="12" placeholder="MSH|..."></textarea>
      <div class="actions">
        <button :disabled="busy || (queue && queue.hard_blown)" @click="submit">提交入站</button>
        <button class="secondary" :disabled="busy || (queue && queue.hard_blown)" @click="loadSample">注入样本 ORU</button>
      </div>
      <p v-if="queue && queue.hard_blown" class="error">入口已硬熔断：在途爆深越限，后续字节流即刻丢弃，待降深核准后方可复归。</p>
      <div v-if="lastReport" class="report-box">
        <h3>最近报告</h3>
        <p>控制号：{{ lastReport.control_id }}</p>
        <p>状态：{{ lastReport.status }}</p>
        <p>问题：{{ $root.fmtIssues(lastReport.issues) }}</p>
      </div>
    </section>
    `,
  };
})();