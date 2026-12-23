import Hero from "@/components/Hero";
import Chaos from "@/components/landing/Chaos";
import { Network, Ready, Rules, Start } from "@/components/landing/Closing";
import Header from "@/components/landing/Header";
import Story from "@/components/landing/Story";

export default function Home() {
  return (
    <>
      <Header />
      <main>
        <Hero />
        <Chaos />
        <Story />
        <Rules />
        <Network />
        <Ready />
        <Start />
      </main>
    </>
  );
}
