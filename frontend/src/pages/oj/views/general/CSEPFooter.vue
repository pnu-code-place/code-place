<script>
import { PRIVACY_POLICY_URL } from "@/utils/constants"

export default {
  data() {
    return {
      privacy_policy_url: PRIVACY_POLICY_URL,
      version: process.env.VERSION,
      github_icon: require("@/assets/github.png"),
      github_url:
        "https://github.com/pnu-code-place/code-place?tab=readme-ov-file#-%EA%B5%AC%EC%84%B1%EC%9B%90",
      report_icon: require("@/assets/icon_bug.png"),
      report_url:
        "https://docs.google.com/forms/d/e/1FAIpQLScRPH-PimZwJ-syYTR01UhTvFIV-V-ByVcSbO1FTfv2lYwR-Q/viewform?usp=publish-editor",
    }
  },
}
</script>

<template>
  <footer>
    <div class="footer-contents">
      <div class="row1">
        <div class="left">
          {{ $t("m.PNUCSEP") }}
        </div>
      </div>
      <div class="row2">
        <div class="left">
          <address>
            {{ $t("m.AddressPNUCSEP") }} <br />
            TEL : 051-510-3737, 3738, 3624 <br />
          </address>
          <p>Copyright© Pusan National Univ. All Right Reserved.</p>
          <p>
            Powered by
            <a href="https://github.com/QingdaoU/OnlineJudge">OnlineJudge</a>
            <span v-if="version">&nbsp; Version: {{ version }}</span>
          </p>
        </div>
        <div class="right">
          <p>
            <a :href="this.github_url">
              <img
                class="github-icon"
                :src="this.github_icon"
                alt="github icon"
              />
              {{ $t("m.Developer") }}
            </a>
          </p>
          <p>
            <a
              href="https://acei2026.notion.site/user-5fbb992225554a69a4a68b87b63356bc"
            >
              {{ $t("m.UserGuide") }}
            </a>
          </p>
          <p>
            <a
              :href="this.privacy_policy_url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ $t("m.PrivacyPolicy") }}
            </a>
          </p>
          <p>
            <a :href="this.report_url" style="padding-left: 5px">
              <img
                class="report-icon"
                :src="this.report_icon"
                alt="report icon"
              />
              {{ $t("m.ReportBugAndInconvenience") }}
            </a>
          </p>
        </div>
      </div>
    </div>
  </footer>
</template>

<style scoped lang="less">
.github-icon {
  width: 18px;
  height: 18px;
}

.report-icon {
  width: 20px;
  height: 20px;
}

footer {
  position: absolute;
  bottom: 0;
  width: 100%;
  min-width: unset;
  height: var(--footer-height);
  background-color: var(--box-background-color);
  color: var(--footer-text-color);
  font-size: 14px;
  display: flex;
  flex-direction: column;
  justify-content: end;
  align-items: center;
  padding: 20px 0;
  --footer-text-color: #ababab;

  .footer-contents {
    width: 100%;
    max-width: var(--global-width);
    margin: auto;
    padding: 0 30px;
    box-sizing: border-box;
    .row1 {
      display: flex;
      justify-content: space-between;
      width: 100%;

      .left {
        font-weight: bold;
      }

      .family-site {
        gap: 10px;
        a {
          color: var(--footer-text-color);
        }
      }
    }

    .row2 {
      display: flex;
      justify-content: space-between;
      align-content: end;
      width: 100%;
      margin-top: 20px;

      .left {
        address {
          font-style: normal;
          font-weight: bold;
        }
      }
      .right {
        display: flex;
        flex-direction: column;
        justify-content: end;

        p {
          display: flex;
          justify-content: end;

          a {
            display: flex;
            align-items: center;
            text-decoration: none;
            color: var(--footer-text-color);
            gap: 5px;
            font-weight: bold;
          }
        }
      }
    }
  }
}
</style>
