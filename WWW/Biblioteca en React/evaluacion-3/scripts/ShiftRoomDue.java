import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.time.Instant;
import java.util.Base64;
import java.util.Properties;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Moves one issued ROOM loan and its Inventory copy to a controlled overdue
 * instant in disposable H2 stores. Never prints database credentials or data.
 */
class ShiftRoomDue {
    private static final Pattern DUE_AT =
            Pattern.compile("(\"dueAt\"\\s*:\\s*\")[^\"]*(\")");

    private record StoreConfig(String url, String user, String password) {}

    private static String decode(Properties config, String key) {
        String encoded = config.getProperty(key);
        if (encoded == null || encoded.isBlank()) {
            throw new IllegalArgumentException("missing_config");
        }
        return new String(Base64.getDecoder().decode(encoded), StandardCharsets.UTF_8);
    }

    private static int countDueFields(String payload) {
        Matcher matcher = DUE_AT.matcher(payload);
        int count = 0;
        while (matcher.find()) count++;
        return count;
    }

    private static String replaceDueFields(String payload, String dueAt) {
        Matcher matcher = DUE_AT.matcher(payload);
        StringBuffer output = new StringBuffer();
        while (matcher.find()) {
            matcher.appendReplacement(
                    output,
                    Matcher.quoteReplacement(matcher.group(1) + dueAt + matcher.group(2)));
        }
        matcher.appendTail(output);
        return output.toString();
    }

    private static int shift(
            StoreConfig config,
            String kind,
            String id,
            String expectedState,
            String requiredField,
            String requiredValue,
            String dueAt,
            int minimumDueFields) throws Exception {
        try (Connection connection =
                     DriverManager.getConnection(config.url(), config.user(), config.password())) {
            connection.setAutoCommit(false);
            try {
                String payload;
                try (PreparedStatement select = connection.prepareStatement(
                        "SELECT payload FROM bec_records WHERE kind=? AND id=?")) {
                    select.setString(1, kind);
                    select.setString(2, id);
                    try (ResultSet row = select.executeQuery()) {
                        if (!row.next()) throw new IllegalStateException("fixture_row_missing");
                        payload = row.getString(1);
                    }
                }
                if (!payload.contains("\"state\":\"" + expectedState + "\"")
                        || !payload.contains("\"" + requiredField + "\":\"" + requiredValue + "\"")) {
                    throw new IllegalStateException("fixture_state_mismatch");
                }
                int dueFields = countDueFields(payload);
                if (dueFields < minimumDueFields) {
                    throw new IllegalStateException("fixture_due_fields_mismatch");
                }
                String changedPayload = replaceDueFields(payload, dueAt);
                String sql = "UPDATE bec_records SET payload=?,due_at=?,version=version+1 "
                        + "WHERE kind=? AND id=? AND state=?";
                int updated;
                try (PreparedStatement update = connection.prepareStatement(sql)) {
                    update.setString(1, changedPayload);
                    update.setString(2, dueAt);
                    update.setString(3, kind);
                    update.setString(4, id);
                    update.setString(5, expectedState);
                    updated = update.executeUpdate();
                }
                if (updated != 1) throw new IllegalStateException("fixture_update_count");
                connection.commit();
                return dueFields;
            } catch (Exception error) {
                connection.rollback();
                throw error;
            }
        }
    }

    public static void main(String[] args) {
        try {
            if (args.length != 4) throw new IllegalArgumentException("arguments");
            Properties properties = new Properties();
            try (var input = Files.newInputStream(Path.of(args[0]))) {
                properties.load(input);
            }
            String loanId = args[1];
            String copyId = args[2];
            Instant due = Instant.parse(args[3]);
            if (!due.isBefore(Instant.now())) throw new IllegalArgumentException("due_not_past");

            StoreConfig orders = new StoreConfig(
                    decode(properties, "orders.url"),
                    decode(properties, "orders.user"),
                    decode(properties, "orders.password"));
            StoreConfig inventory = new StoreConfig(
                    decode(properties, "inventory.url"),
                    decode(properties, "inventory.user"),
                    decode(properties, "inventory.password"));

            int loanDueFields = shift(
                    orders, "LOAN", loanId, "ACTIVE", "mode", "ROOM",
                    due.toString(), 2);
            int copyDueFields = shift(
                    inventory, "COPY", copyId, "ROOM", "loanId", loanId,
                    due.toString(), 1);
            System.out.printf(
                    "{\"result\":\"UPDATED\",\"loan_rows\":1,\"copy_rows\":1,"
                            + "\"loan_due_fields\":%d,\"copy_due_fields\":%d,\"due_at\":\"%s\"}%n",
                    loanDueFields, copyDueFields, due);
        } catch (Throwable error) {
            String type = error.getClass().getSimpleName().replaceAll("[^A-Za-z0-9]", "");
            System.out.printf(
                    "{\"result\":\"ERROR\",\"error_type\":\"%s\"}%n",
                    type.isBlank() ? "Error" : type);
            System.exit(1);
        }
    }
}
