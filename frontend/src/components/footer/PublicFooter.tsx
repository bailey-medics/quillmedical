/**
 * PublicFooter Component
 *
 * Footer for public-facing pages with grouped navigation links
 * and copyright information.
 */

import { Container, Group } from "@mantine/core";
import PublicBodyText from "@/components/typography/PublicBodyText";
import classes from "./PublicFooter.module.css";
import publicAsset from "@lib/publicAsset";

interface FooterLink {
  label: string;
  link: string;
}

interface FooterGroup {
  title: string;
  links: FooterLink[];
}

const data: FooterGroup[] = [
  {
    title: "Platform",
    links: [
      { label: "Any device", link: "/any-device" },
      { label: "Assessments", link: "/assessments" },
      { label: "For educators", link: "/for-educators" },
      { label: "EoEETA", link: "/optical-diagnosis-polyps" },
      { label: "Accessibility", link: "/accessibility" },
      { label: "Security", link: "/security" },
      { label: "Clinical records", link: "/clinical-records" },
    ],
  },
  {
    title: "Company",
    links: [
      { label: "About", link: "/about" },
      { label: "Pricing", link: "/pricing" },
      { label: "Contact", link: "/contact" },
      { label: "Careers", link: "/careers" },
      { label: "Information", link: "/company-information" },
    ],
  },
  {
    title: "Legal",
    links: [
      { label: "Privacy policy", link: "/privacy-policy" },
      { label: "Terms of service", link: "/terms-of-service" },
      { label: "Cookie policy", link: "/cookie-policy" },
      // The statement the accessibility regulations require, beside the
      // other legal pages. The Platform group's "Accessibility" is the
      // overview; getByRole with an exact name tells the two apart.
      { label: "Accessibility statement", link: "/accessibility-statement" },
    ],
  },
];

export default function PublicFooter() {
  const groups = data.map((group) => {
    const links = group.links.map((link) => (
      <PublicBodyText key={link.label}>
        <a className={classes.link} href={link.link}>
          {link.label}
        </a>
      </PublicBodyText>
    ));

    return (
      <div className={classes.wrapper} key={group.title}>
        <div className={classes.title}>{group.title}</div>
        {links}
      </div>
    );
  });

  return (
    <footer className={classes.footer}>
      <Container className={classes.inner} size="lg">
        <div className={classes.logo}>
          <img
            src={publicAsset("/quill-name-long-white-amber.png")}
            alt="Quill Medical"
            className={classes.logoImage}
          />
          <PublicBodyText>
            Online learning and assessment for clinicians, built by clinicians.
          </PublicBodyText>
          {/* The certificate is renewed every year: take this logo
              down if it lapses. */}
          <a className={classes.certification} href="/company-information">
            <img
              src={publicAsset("/cyber-essentials-logo.png")}
              alt="Bailey Medics Ltd is Cyber Essentials certified"
              className={classes.certificationImage}
            />
          </a>
        </div>
        <div className={classes.groups}>{groups}</div>
      </Container>
      <Container className={classes.afterFooter} size="lg">
        <PublicBodyText>
          © {new Date().getFullYear()} Quill Medical. All rights reserved.
        </PublicBodyText>
        <Group gap="xs" className={classes.social} justify="flex-end">
          <PublicBodyText>
            <a href="mailto:info@quill-medical.com" className={classes.link}>
              info@quill-medical.com
            </a>
          </PublicBodyText>
        </Group>
      </Container>
    </footer>
  );
}
