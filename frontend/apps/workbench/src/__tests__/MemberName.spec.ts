import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import MemberName from "../shared/components/MemberName.vue";

describe("MemberName", () => {
  it("renders safe display name, optional title, and confirmed bot badge", () => {
    const wrapper = mount(MemberName, {
      props: {
        member: {
          member_key: "uid:bot_01",
          display_name: "群助手",
          latest_title: "值班员",
          is_bot_confirmed: true,
        },
      },
    });
    expect(wrapper.text()).toContain("群助手");
    expect(wrapper.text()).toContain("值班员");
    expect(wrapper.text()).toContain("BOT");
  });
});
