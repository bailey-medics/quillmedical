import PublicDarkBackground from "@/components/background/PublicDarkBackground";
import PublicHeroBackground from "@/components/background/PublicHeroBackground";
import PublicLightBackground from "@/components/background/PublicLightBackground";
import PublicLayout from "@/components/layouts/PublicLayout";
import PublicTitle from "@/components/typography/PublicTitle";
import PublicBodyText from "@/components/typography/PublicBodyText";
import { Anchor, Container, Stack } from "@mantine/core";
import PublicMantineProvider from "../PublicMantineProvider";
import "../global-styles";
import { createRoot } from "react-dom/client";

createRoot(document.getElementById("root")!).render(
  <PublicMantineProvider>
    <PublicLayout>
      <PublicHeroBackground>
        <Container size="lg" py="xl">
          <Stack align="center" gap="md" py="xl">
            <PublicTitle title="Company information" />
            <PublicBodyText justify="centre">
              Quill Medical is a trade name of Bailey Medics Ltd, also trading
              under the trade name of{" "}
              <Anchor
                href="https://letsdodigital.org/"
                c="secondary.5"
                underline="always"
              >
                Let&rsquo;s Do Digital
              </Anchor>
              .
            </PublicBodyText>
          </Stack>
        </Container>
      </PublicHeroBackground>

      <PublicLightBackground>
        <Container size="lg" py="xl">
          <Stack align="center" gap="md" py="xl">
            <PublicTitle title="Registered address" size="md" c="white" />
            <PublicBodyText justify="centre">
              Brooklands Place
              <br />
              Unit 5
              <br />
              Brooklands Road
              <br />
              Sale
              <br />
              Cheshire
              <br />
              United Kingdom, M33 3SD
            </PublicBodyText>
          </Stack>
        </Container>
      </PublicLightBackground>

      <PublicDarkBackground>
        <Container size="lg" py="xl">
          <Stack align="center" gap="md" py="xl">
            <PublicTitle title="Company details" size="md" c="white" />
            <PublicBodyText justify="centre">
              Company number: 15604352
            </PublicBodyText>
            {/* The certificate is renewed every year: update these
                details then, or take them down if it lapses. */}
            <PublicBodyText justify="centre">
              Cyber Essentials certified on 7 December 2026, for the whole
              organisation.
              <br />
              Certificate number: dcb5ce72-ce82-4d81-9b98-7a72eb71ea3e
              <br />
              Recertification due by 7 December 2027
            </PublicBodyText>
          </Stack>
        </Container>
      </PublicDarkBackground>
    </PublicLayout>
  </PublicMantineProvider>,
);
